# Radiolack rewrite: scoping

Status: v0 merged into `main` and released as 0.2.0 on 2026-11-10 (started
on the `rewrite` branch on 2026-11-08), and accepted by the owner the same
day with one check left (see v0 below). v1, remote access, started on
2026-11-11. v2, the scanners, was designed with the owner on 2026-11-12,
and v3, Radiolack next to the receiver, on 2026-11-14. Coverage and
precision, and the milestones that follow it up to v4, were designed with
the owner on 2026-11-16
([`coverage-and-precision.md`](coverage-and-precision.md),
[`later-milestones.md`](later-milestones.md)).
The plugins, decoders that Radiolack ships, and their interface were
designed with the owner on 2026-12-03 ([`plugins.md`](plugins.md)), and
their local outputs and the transmit functions built and greyed on
2026-12-06 ([`outputs-and-transmit.md`](outputs-and-transmit.md)).
Visual reference: [`ui-mockup.html`](ui-mockup.html), validated on 2026-11-08
(simulated data, no receiver, no audio).

This document fixes what the rewritten Radiolack is, what it is not, how it is
built and in which order. The first milestone replaced the Gqrx-driven airband
tool on `main`; that tool stays in the history under the tag `v0.1.0`.

## Purpose

Radiolack becomes a standalone, receive-only SDR program for every frequency
its receiver covers, with a ham-focused interface: a band plan strip names
what each range is used for, with detailed plans inside the amateur bands. It
reads I/Q samples from an SDR receiver, shows a full-screen spectrum and
waterfall, demodulates and plays the signal, and scans the bands for
activity. It runs as a desktop application, or as a service on a computer
next to the receiver, and can let a phone, a tablet or another computer
control it and listen to it over the local network. It depends on no other
radio program, only on receiver drivers.

## Decisions

| Date | Decision |
| --- | --- |
| 2026-11-08 | Standalone program for the amateur bands, inspired by SDR++, SDR#, SDRangel and OpenWebRX+. No dependency on Gqrx or any other radio program; receiver drivers (rtl_tcp, librtlsdr, SoapySDR) are fine. |
| 2026-11-08 | Receive-only. Transmit stays out of scope until the owner holds an amateur licence, and would then need a decision of its own. |
| 2026-11-08 | Same repository, rewritten from scratch on the `rewrite` branch. The name "Radiolack" shows discreetly in the top-left corner of the UI. |
| 2026-11-08 | Spectrum and waterfall fill the screen; discreet buttons open panels for fine-tuning; many display options; peak scanner and sweep scanner. |
| 2026-11-08 | Desktop application. A Settings option turns on a built-in web service so a phone, a tablet or another computer can control it and receive its audio. |
| 2026-11-08 | Phones are first-class remote clients (touch, portrait and landscape). No receiver is ever plugged into a phone. |
| 2026-11-08 | Maximum compatibility: the owner uses an iPhone, but every mainstream browser and the three desktop systems are targets. |
| 2026-11-08 | Making the program available to the public is the long-term goal: distributing it so that anyone can install it at home. Opening a receiver to anyone on the internet (a public WebSDR) is not a goal. |
| 2026-11-08 | The UI mockup is the visual reference. It can still change deeply. |
| 2026-11-08 | Desktop shell for v0: the system's WebKitGTK through PyGObject, validated by spike 1. Windows and macOS shells are chosen before v4. |
| 2026-11-09 | UI code: plain JavaScript ES modules served as they are, with no build step. Types are written in JSDoc comments and checked by TypeScript; only that check needs Node. Revisit if the UI needs a framework or npm libraries. |
| 2026-11-09 | English only: code, identifiers, comments, documentation and the interface. No other language and no translation layer; this replaces the English and French interface planned on 2026-11-08. |
| 2026-11-09 | All frequencies: Radiolack tunes and labels the whole range of its receivers, not only the amateur bands. The band plan covers 9 kHz to 6.425 GHz with a simplified European table (ITU Region 1 allocations named by their main use) and simplified IARU Region 1 plans inside the amateur bands ([`band-plan.md`](band-plan.md)). This replaces "for the amateur bands" (2026-11-08) and answers the open question on tuning. |
| 2026-11-09 | Browser tests (Playwright: Chromium, Firefox and WebKit) run headless and only on request (`RADIOLACK_BROWSER_TESTS=1`), as CI does; the usual test commands launch no browser. |
| 2026-11-09 | Persistence: the engine saves everything, in `$XDG_CONFIG_HOME/radiolack` (`settings.json` and `bookmarks.json`, each with a format version), including the interface's own settings: the page's origin, and with it the browser's storage, changes with the port at each start. Receiver settings are saved per receiver (the simulated band, each `--rtl-sdr` device, each `--rtl-tcp` address). Until remote access, one set of interface settings is kept, that of the interface that changed one last, which the next interface opens with; open interfaces keep their own. v1 keeps them per device. Remote access is never saved. A file Radiolack cannot read is set aside, never overwritten. |
| 2026-11-09 | rtl_tcp address: the address is only the way to the receiver, and changes with the networks the computers are on. The user gives the address that works where they are, on the command line or in the Source panel, and Radiolack says when it does not answer; it does not try several addresses by itself. One set of rtl_tcp settings is kept whatever the address, with the address used last, which `--rtl-tcp` without an address reopens. This replaces "each `--rtl-tcp` address" in the persistence decision above. |
| 2026-11-10 | Source choice: the Source panel's Receiver list switches between the simulated band, a receiver plugged into this computer and an rtl_tcp server while Radiolack runs; each keeps its own settings. Without `--rtl-sdr` or `--rtl-tcp`, Radiolack opens the source used last, the simulated band the first time. |
| 2026-11-10 | Installation: each system gets its usual installer. The Debian package comes first, for Debian 12 or later and Ubuntu 24.04 or later, on the system's Python and libraries, with a menu entry and an icon; the owner's v0 check uses it. The macOS (.dmg) and Windows (.msi or .exe) installers come with their window shells, before v4. |
| 2026-11-10 | Updates: at start, Radiolack says when a newer version is out, with a button that installs it and restarts Radiolack; Settings checks on demand and can turn the check at start off. On Linux the update comes from a signed APT repository and upgrades Radiolack only, once the system has asked for the administrator's password. The button shows in the local window only, never through remote access. The check is the only connection Radiolack makes besides the receiver and its clients, and carries no identifier. It needs published packages: see the publication decision below. |
| 2026-11-10 | Licence: GPL-3.0-or-later, copyright OGD09. It is the licence of most SDR software (Gqrx, SDR++, SDRangel, GNU Radio), whose code Radiolack can then reuse; anyone who distributes a modified Radiolack must publish its source under the same licence. Every dependency fits it (aiohttp: Apache-2.0; NumPy: BSD; PyGObject, GTK and WebKitGTK: LGPL), and so do GPL drivers that installers may carry, such as librtlsdr. Set aside: the AGPL, OpenWebRX's choice, whose duties for versions used over a network Radiolack's private remote access does not call for, and permissive licences, which allow closed versions. |
| 2026-11-10 | Versions: three numbers, X.Y.Z, the middle one for new features and the last one for fixes. Each release is an annotated tag `vX.Y.Z` on `main`, made with `packaging/release.py`; between releases `main` holds the next development version, X.Y.Z.dev0, so that a package built from it installs over the release. The airband explorer is `v0.1.0`, its own version, and the rewrite starts at `v0.2.0`. A published tag never moves. |
| 2026-11-10 | Publication: the repository becomes public. Updates need packages that Radiolack can fetch without the owner's credentials, and the packages hold the Python code anyway. The history was audited first (2026-11-10) and stays as it is: rewriting it would not remove the commits GitHub keeps for pull requests. The owner switches the repository's visibility. |
| 2026-11-10 | Releases are built, checked and published by GitHub Actions from their tag, never from a computer, with security first: the tag must be annotated, on `main` and name the version its commit holds; the tests, the interface checks and the package's installation on each supported system run on that commit, without any cache; the package is reproducible and published with its checksum and, once the repository is public, an attestation of its build, by one job in a `release` environment whose protection rules the owner sets. Every action is pinned to a commit and updated by Dependabot a week after its release, and actionlint and zizmor check the workflows. The APT repository's signing key is decided with that repository. |
| 2026-11-10 | APT repository: the owner signs it on their computer, with the signing subkey of an Ed25519 key whose primary key stays offline, in the owner's password manager, with its revocation certificate; another computer of the owner's may get a signing subkey of its own later. One suite, `stable`, and one component, `main`, with architecture-independent packages; the indexes also stay under their checksum (Acquire-By-Hash), so that a web cache never pairs an old index with a new Release file. `packaging/apt_repository.py` signs only what the key signed before and the packages it is given, once gpgv has checked the repository's signature: a published version never changes. No `Valid-Until`: apt would refuse the repository whenever the owner did not sign it again in time. Without it, someone who could change the published site could serve an old index, which apt would accept; HTTPS keeps others on the network from doing it. apt refuses a signature by an expired key: the signing subkey's expiry is extended, and a release carries the new public key, well before it expires (the tests fail a year before). The package adds the repository's source and key as configuration files in /etc/apt, the key in /etc/apt/keyrings rather than /usr/share/keyrings: a removed but not purged package keeps its source, and apt update would fail without the key. GitHub Pages serves the `gh-pages` branch, which `packaging/publish_apt.py` updates only with a release that its tag rebuilds, byte for byte, on the owner's computer, and pushes only once the owner agrees. |
| 2026-11-10 | Updates, first part: the owner chose the alert before the button. Radiolack says when a newer version is out and sends the user to the system's software updates, which install it from the APT repository; the button that installs it, with the administrator's password, comes later if still wanted. The check needs no privilege: it runs apt as the user, with Radiolack's APT source alone and none of the system's apt configuration (other repositories, proxies, hooks), in a temporary folder, so that it never touches the system's package lists, and compares the repository's latest version with the installed package's. Only a Radiolack that runs from the Debian package checks. A check that fails stays in Settings: the notice shows only a newer version, or one installed since the start, which runs once Radiolack restarts. |
| 2026-11-11 | Remote access, answering spike 3: Radiolack makes its own local certificate authority, which each device installs once, after checking its fingerprint against Settings. Safari's WebSocket refuses a certificate that the device does not trust, even after the user accepts the warning, so plain self-signed certificates would not do. The root's key signs one intermediate, which name constraints limit to private IPv4 addresses and to names ending in `.local`, `.home.arpa` and `.internal`, then is destroyed: even stolen, the authority can vouch for no Internet site. The intermediate signs a new server certificate at each turn-on. Set aside: Tailscale certificates (a third-party account, an app on each device, names published in Certificate Transparency logs, the VPN even at home) and a domain with Let's Encrypt (a yearly cost, DNS credentials on the computer, routers that block private DNS answers); the user's own certificate may come later. Remote access is off at each start, and only this computer's interfaces turn it on; it listens on port 8443 by default, on this computer's private IPv4 addresses only, for peers on those networks, and never asks for a port forward or touches the firewall. A device pairs with an 8-character code (40 bits), answered after a second when wrong; 10 wrong codes block it until a new code is made, which signs every device out. A paired device keeps a `__Host-` session cookie, of which the computer keeps only a hash, until it is forgotten in Settings or unused for 90 days. Paired devices control the radio, sources and bookmarks included, but not remote access, the update check, the rtl_tcp server's address or where the settings are saved. `remote.json` keeps the port, the code, the paired devices and the authority, which replaces "Remote access is never saved" (2026-11-09): whether it is on is never saved. A key for the other accounts of a shared computer, which reach 127.0.0.1 as it is, waits for v4. Order: remote access, then listening on the iPhone (touch gesture, audio session, wake lock), then interface settings per device. |
| 2026-11-12 | v1 goes on with remote use from outside the home, then interface settings per device; this replaces the order of 2026-11-11. Listening on the iPhone ends without a wake lock: with Safari's playback audio session, the iPhone keeps playing with its screen locked (spike 2). Away from home, Radiolack runs on a computer next to the receiver, without a window, and devices reach it through the user's VPN: rtl_tcp's samples (16 Mbit/s at 1.024 MS/s) are too much for most links. A device's stream carries 2.2 Mbit/s: 2 Mbit/s of spectrum (30 frames per second) and 0.2 Mbit/s of PCM audio, so remote devices first get a lighter spectrum, then Opus audio. How remote access turns on without a window is an open question. |
| 2026-11-12 | Lighter stream for remote devices, as the owner chose: about 15 spectrum frames per second, each the mean power of two, in at most 2048 bins, each the highest of the bins it groups, so that narrow signals stay visible, and deflate (RFC 7692) on remote access's stream; this computer's window keeps every frame and every bin. Measured on the simulated band, a device's spectrum drops from 2 Mbit/s to 0.12 Mbit/s, about 0.3 Mbit/s with the PCM audio. A device's finest zoom becomes 16 of its bins, 18.75 kHz at 2.4 MS/s instead of 4.7 kHz. Set aside for now: a device that sends its view and gets only the visible bins, which keeps the detail but loses the waterfall's history at each zoom. When frames come slower than its lines, the waterfall repeats the latest frame, so that it keeps its speed. A remote stream keeps at most 16 KiB unsent, in its socket and its transport: over a link slower than the stream, the system's send queue otherwise grew without end and the delay with it (15.6 s after 60 s at 250 kbit/s), whereas the engine now drops old frames and the delay stays near 5 s at that rate, held by the TLS layer's buffers; Opus audio should leave them empty on such links. |
| 2026-11-12 | Remote access without a window, answering open question 3: the owner chose an option at start. `--remote [PORT]` turns remote access on at start, as Settings does, on PORT or the port used last, which it keeps, so that a computer without a window chooses its port too. Radiolack prints the addresses, the authority's fingerprint and the access code, as the owner agreed: a computer without a display has nowhere else to show them, and the code then lands wherever the output goes, a service's journal for instance. When remote access cannot turn on, without an address on a local network yet or on a port in use, Radiolack exits with status 1, so that a service manager starts it again. Only this computer turns remote access on, by its interface or by this option, which replaces "only this computer's interfaces turn it on" (2026-11-11); whether it is on is still never saved, and no setting turns it on. Settings stays on 127.0.0.1, which an SSH tunnel reaches. Set aside: Settings as the only way, through an SSH tunnel after each start, which a computer that restarts alone could not follow. |
| 2026-11-12 | Updates, no install button: the owner keeps the system's software updates, or apt in a terminal, which install a newer Radiolack well enough, and drops the button of 2026-11-10 that would install it with the administrator's password and restart Radiolack. The alert at start stays as it is, and Radiolack installs nothing itself. |
| 2026-11-12 | Opus leaves v1, as the owner chose: with the lighter stream, a device needs about 0.3 Mbit/s with the PCM audio, which the home Wi-Fi and a VPN carry, so Opus audio comes only if a mobile link shows dropouts. This replaces "then Opus audio" in the first decision of 2026-11-12. |
| 2026-11-12 | Interface settings per device, as the owner validated: each paired device keeps every preference that its interface gives (the display, the palette, the volume, the tuning step, the band plan's choice of mode, the scanners' settings), starting from this computer's, which it follows until it changes one. This computer's interfaces, which cannot be told apart, keep their one set, that of the interface that changed one last. A device's set goes with it, forgotten in Settings, unused for 90 days or signed out by a new code: paired again, it starts from this computer's. The sets are kept in `remote.json`, in each device's record, so that a device and its settings come and go together; `settings.json` keeps this computer's, today's single set. A set has the limits of today's (100 values), for at most 20 devices. Neither the files' format version nor the protocol's changes: an older Radiolack reads the devices without their settings, which it drops at its next write, and a new protocol version would stop the interface that a running Radiolack reads from the disk at each request, from the installation of a newer package until Radiolack restarts. Set aside: the browser's storage on each device, which Safari erases after seven days of use without a visit to the site and private browsing never keeps, and one set shared with the devices, whose volume and layout would overwrite the window's. The scanners' settings may become the engine's, shared by every interface, when v2 moves the scanners into the engine. |
| 2026-11-12 | Scanners, as the owner validated: the engine runs them for every interface, and the interface shows and drives them. One detector finds the signals at least a threshold above the local noise, with the airband explorer's method ([`lessons.md`](lessons.md): the median of the nearby bins, the receiver's edges and its centre left out, two detections in a row), in the FFTs that the engine computes anyway, averaged over about a third of a second, at full resolution whatever the device. One list of the signals found, with Tune and Ignore, shows on every interface and marks the spectrum. The memory scan watches every ticked bookmark of the receiver's span at once, from the power of each one's channel in the same FFTs, jumps to the strongest active one, lets the squelch confirm, and goes on once the channel has stayed silent for the resume time: there is no dwell per channel. The sweep steps the receiver across a range in overlapping windows ([`lessons.md`](lessons.md)), with 0.4 s of settling then the time per window at each, pass after pass until stopped, then brings the receiver and the VFO back where they were; its signals join the same list. It needs a source that retunes, an RTL-SDR on this computer or behind an rtl_tcp server whose link keeps up with the receiver: at 2.4 MS/s and 0.5 s per window, a pass takes about 15 s across 70 cm, 30 s across the airband and 1.5 min across 23 cm. The scanners' settings become the engine's, shared and saved with the settings: detection on or off, the threshold, the resume time, the time per window, the sweep's range and up to 200 ignored frequencies, kept across restarts. This replaces "the scanners' settings" among each device's preferences (2026-11-12): only "Mark on the spectrum" and the tab shown stay each interface's own, and the scanner preferences saved so far are dropped. Set aside: detection in each interface, which gives each device its own list, coarser bins on a phone (2048) and no history; a dwell per channel, which takes 2.5 s to go round ten bookmarks at 0.25 s each and misses short bursts; a threshold of the sweep's own; and a panorama of the swept range, which may come later: while it sweeps, the spectrum shows each window as it passes. |
| 2026-11-12 | Scanners and the one receiver: detection follows the receiver and changes nothing. One scan runs at a time, the memory scan or the sweep, and starting one stops the other. Tuning by hand from any interface (the VFO, the centre frequency, the sample rate or the source) stops it, as the interface's memory scan did; the mode, the filter, the squelch and the gain do not. Every interface may start and stop a scan, paired devices included, as they control the rest of the radio (2026-11-11). A running scan keeps the engine reading, and the receiver open, without any interface, until it is stopped: started from an iPhone, it goes on with the iPhone locked. Whether a scan runs is never saved, so none runs at start, as with remote access. Detection alone keeps nothing open: it runs while the engine reads for an interface or for a scan. Every interface's status line names the scan that runs. |
| 2026-11-12 | Observations, as the owner validated: the engine keeps what it detects in `observations.json`, in the settings folder, written by the same store as the other files (whole-file writes, readable by the user only, an unreadable file set aside, its problems in Settings > Storage), at most every 10 minutes and when Radiolack stops. It holds one entry per channel, detections within 1.5 kHz of each other merged: when it was first and last detected, how many transmissions, how long it was active, its highest margin and 24 counters by hour of the day. At most 2000 channels, the least recently detected going first, and a channel undetected for 90 days is forgotten: about 0.6 MB at most. Neither the simulated band nor the ignored frequencies are recorded, and nothing but frequencies, times and levels is kept: no audio and no samples. A History tab lists the channels, with Tune, Bookmark and Clear. The observations stay apart from the airband explorer's history: `data/` is neither read nor imported. Set aside: a journal of each transmission (JSON Lines or SQLite, several MB), which may come if the counters fall short, and `$XDG_STATE_HOME`, the XDG folder for a history, which would be a second folder to document, protect and keep apart in the tests. |
| 2026-11-12 | Scanners in the protocol: a `scanner` state (the settings, the scan running, its progress and why it stopped), a `peaks` message (at most 50 recent signals, at most once a second and only when they change), the observations, sent only to an interface that asks for them, and `scanner` and `observations` messages from the interfaces. The protocol stays at version 6, and the hello lists the scanners that the engine runs: a newer page on an older engine greys out only what that engine lacks, and an older page ignores the new messages. Version 7 would stop every page loaded between a package's installation and Radiolack's restart, since the server reads the interface from the disk at each request: a device facing a computer without a window could then neither use Radiolack nor restart it. Serving the interface as it was read at start would remove that case for every later version; it does not depend on v2 and is left for later. |
| 2026-11-12 | v2's budget and order: the scanners add at most 2% of one core on the owner's laptop (spike 4); a scan without any interface costs what the engine costs for one, 12 to 15% of one core, and rtl_tcp, while it runs. Pull requests, in this order, each with its documentation and tests: this design; detection and its list in the engine, with the shared settings and the ignored frequencies, in place of the interface's own detection; the memory scan in the engine, in place of the interface's; the observations and the History tab; the sweep, with which the memory scan also visits the bookmarks outside the receiver's span. The tests need no receiver: detection and the memory scan run on the simulated band, the sweep against the fake rtl_tcp, which gains carriers at fixed frequencies. |
| 2026-11-12 | History and paired devices, as the owner chose: every interface may clear the History, a paired device's included, as it changes the bookmarks; Clear and Clear all wait for a second press on every device. With the observations' pull request, a channel gathers the signals found within 1.5 kHz of it or within a quarter of their width, as the list of the signals found does, so that a wide FM signal whose centre of power moves with the voice stays one channel. |
| 2026-11-12 | The sweep, as the owner chose, comes alone in its pull request; the memory scan's visits to the bookmarks outside the receiver's span come in the next. Its windows lie a quarter of the sample rate apart at most, the first and the last a tenth of the rate inside the range, and a narrower range gets two: every frequency of the range then lies in the part that detection searches of a window, but a signal at a window's centre only in its neighbours'. So the time per window holds two searches of detection, each averaging half of it, and a signal is confirmed, two detections in a row, within one window, without waiting for the settling of the next. A window's time counts from its first samples, which the source labels with the settings they were taken with; the sweep moves on when, 2 s after asking for a window, the samples still come from elsewhere, as when the tuner keeps the frequency within its range. A client's stop, or a window that the receiver refuses, brings the receiver and the VFO back; tuning by hand and another source leave them where they are, and while the sweep runs, the receiver's saved settings are those it comes back to, so that a restart meanwhile finds the receiver where the user left it. The scanner state names the scan that its stop reason is about, so that each tab shows only its own, and while the sweep runs, the memory scan's bookmarks are those of the span it comes back to, which a memory scan started then watches. Set aside: the sweep on the simulated band, which does not tune. |
| 2026-11-12 | The memory scan's visits to the ticked bookmarks outside the receiver's span, as the owner validated: only with a receiver that tunes, and only when a ticked bookmark within its reach lies outside the span; otherwise nothing changes, and with the simulated band the scan watches the span's alone. The bookmarks within reach take as few windows as the engine finds, each in the part of a window that detection searches, the span's included, and the scan visits them in turn, in frequency order from the window nearest the receiver, the lowest after the highest. It watches each window for a fixed 1 s once the noise there is known, and again after each channel it stopped on, with no setting of its own; a window whose samples do not come within 2 s is left, as with the sweep. Each visit leaves the bookmarks unwatched for about 0.75 s, the receiver's 0.4 s of settling and the noise's 0.33 s: with N windows, a transmission shorter than about 1.75 × N − 1 s may be missed, 2.5 s with two windows. A stop while watching brings the receiver and the VFO back where the scan found them, once it moved the receiver; on a channel they stay, so that a stop keeps what is heard; tuning by hand and another source leave them where they are. While either scan runs, the receiver's saved settings are those of its start. The protocol stays at version 6: `memory.watched` lists every bookmark the scan visits, the scanner state gains the number of windows and the window visited, and the list marks the ticked bookmarks beyond the receiver's reach. Set aside: a time per window for the memory scan, and windows centred on their bookmarks rather than starting from the lowest, which may come later. |
| 2026-11-13 | Navigation past the span, as the owner chose after a study of the conventions of eight SDR programs, intuitiveness first. With a receiver that tunes, the view goes past the span, out to ten spans wide with its centre within the receiver's reach; zooming out holds at the span's width before going past it, and the simulated band keeps the view within its span. Nothing is measured outside the span, and nothing there may look like a measurement: the span stands as a lit window whose light fades away from its edges into a darker background, where the grid goes on, blurred and fading too, and the band plan's colours rise as a faint glow from the strip; nothing stands where the trace would be, and the waterfall stays plain; beyond the receiver's reach, hatching. A first version held the trace's place with a flat blurred line at the span's noise level; after a try, the owner chose the fading light from captures of three other decors (nothing, the light, the trace dissolving within 40 px of the edge), as a flat line also reads as a quiet band. Every way of tuning outside the span follows one rule: the span moves so that the frequency sits a 32nd of the span above its centre (75 kHz at 2.4 MS/s), with the channel at least 5 kHz from the centre, clear of the DC residue; this replaces the quarter of the span used so far, so that the new span shows about as much on each side of the frequency. A click outside the span tunes there, beyond the receiver's reach to the nearest frequency. Before it, a mouse sees an outline of where the span would go and a tip, which warns when the click stops a scan; after it, the frequency shows at once, a dashed outline marks the span on its way and the old span's spectrum dims until frames come. A view that showed the whole span shows the new one; another stays where it is while it shows the VFO. A label at the spectrum's edge gives the VFO's frequency when it lies outside the view, and brings the view back to it. While the view does not frame the span, a small button with an icon (two bars, an arrow between them) at the bottom right of the spectrum frames it again, as the 0 key does; the owner asked for an icon rather than a word after a first try. The band strip shows a band's ranges while they average 12 px, else the whole band as one block, named in full, by a new optional `short` name or not at all, which a click frames. Pull requests, in this order: this one; moving the span (the jump at the edge for the wheel, the arrow keys and the step buttons, Shift and drag to move the span, Shift and click, Page Up and Page Down); the waterfall realigned when the span moves, with a blurred memory of the spectrum last seen outside the span if the owner wants it. Set aside: any activity shown outside the span that was not measured there (a measuring display must not invent signals), bumps or a noise texture in the decor, which would imitate a measurement, and History marks outside the span. |
| 2026-11-13 | Moving the span, as the owner narrowed it after trying the first pull request: dragging the view, which never moves the VFO, and a click outside the span cover the rest. A step of the wheel, the arrow keys or the − and + buttons that would enter the outer tenth of the span, which the receiver's filter dims, moves the span by the rule above, as SDR++ does in its normal tuning mode: about every megahertz at 2.4 MS/s. One move at a time: steps made while the receiver settles add up from where the VFO shows, and apply once frames come from the new span, so that a fast wheel or a held button never sends a burst of changes. The simulated band's VFO still stops at its edge. The realigned waterfall comes forward into the same pull request, since each jump would otherwise clear it: when the same receiver's span moves by less than its width, at the same sample rate and FFT size, each line keeps its frequencies and shows within the span only, what left the span going and the new part starting empty; the peak hold moves the same way. A longer move, another rate or FFT size, or another receiver starts them again, and the sweep's overlapping windows now leave their lines in the waterfall. Kept in reserve: Shift and drag to move the span, Shift and click, and Page Up and Page Down. The blurred memory stays the owner's choice. |
| 2026-11-14 | The server reads the interface's files once, when Radiolack starts, and serves them from memory, as the scanners' protocol decision of 2026-11-12 left for later: upgraded while it runs, Radiolack keeps serving the interface it started with, to its window and to remote devices, until it restarts. A page then always comes from its engine's version, and a new protocol version no longer stops a page loaded between a package's installation and Radiolack's restart, which could leave a device facing a computer without a window with no way to use Radiolack or restart it. A file that cannot be read stops Radiolack at start, with a message that names it, before it listens. A change to the interface's files shows after a restart, from the source tree too. |
| 2026-11-14 | v3 becomes Radiolack next to the receiver, for the owner's own use, as the owner chose after v2: a computer beside the antenna runs Radiolack as a service, without a display, which devices use through remote access, at home and through a VPN, while the owner's laptop keeps its window and a receiver of its own. Each Radiolack keeps its own settings, bookmarks and History. v3 also answers the two open questions, wide FM and recording (below). SoapySDR devices, HF and the other regions' band plans, the former v3, wait until the public release is the goal again, before v4. Set aside: bookmarks shared between two Radiolacks, and a window that shows another computer's Radiolack, which may come later. |
| 2026-11-14 | The service, as the owner chose: the Debian package installs a systemd unit, `radiolack.service`, and never enables or starts it; `systemctl enable --now radiolack` does, as the administrator's choice. It runs Radiolack under a dynamic user (`DynamicUser`) in the `plugdev` group, which the receivers' device rules let in, within systemd's sandbox: the users' homes hidden, the system's files read-only, no privilege, a private temporary folder, and only the address families, devices and system calls that Radiolack needs, so that a flaw in remote access reaches neither a user's account nor the system. Its settings, History and recordings live in its state directory, `/var/lib/radiolack`. The unit runs `radiolack --ui none --rtl-sdr --remote --port 8080`: enabling it is the administrator's choice of `--remote` given at start, so only this computer still turns remote access on, and no setting or saved state does. The fixed local port lets an SSH tunnel, with that port on both ends, reach this computer's interface: Settings, the update notice and the full spectrum. The access code lands in the system's journal, which only administrators read. The unit starts once the network is up and starts again 10 s after a failure, such as remote access without an address yet; the package restarts it after an upgrade when it runs, stops it before its removal, and removes its state directory, recordings included, when purged. `systemctl edit radiolack` changes its options. A receiver serves one program at a time: an rtl_tcp service or another Radiolack on the same receiver must stay stopped. Set aside: a user service, simpler but with every right of the user's account, which the package could not restart after an upgrade, and a package without the window's toolkit for computers without a display, which may come with arm64. |
| 2026-11-14 | A computer that restarts alone, as the owner chose: `--scan memory` or `--scan sweep` starts that scan at each start, with its saved settings, so that after a power cut or an upgrade the computer goes on scanning and the History fills without any interface. Only this option starts a scan at start: whether one runs is still never saved. A scan that cannot start is reported in the output and in the scanner's state, and Radiolack runs on without it. Remote access follows this computer's addresses while it is on: within 30 s of a change, such as a VPN that comes up after the start or a new address from the router, it listens on the new set of private addresses, with a new certificate that names them, and the devices on an address that remains reconnect by themselves, as when remote access turns off and on. |
| 2026-11-14 | Wide FM, answering open question 2, as the owner chose: a WFM mode, mono, for FM broadcast, with a 50 µs de-emphasis, the European value (the Americas' 75 µs comes with their band plans), filter widths of its own (180 kHz by default, up to 250 kHz) and audio at 32 kHz in that mode only, which holds broadcast's 15 kHz of audio; the other modes keep 12 kHz. Audio frames already carry their rate, and an older page ignores a mode it does not know, so the protocol stays at version 6: `modes` and `audio_modes` gain WFM. In WFM a device's stream grows to about 0.65 Mbit/s, 0.5 Mbit/s of it PCM, which the home Wi-Fi and a VPN carry. The band plan gives FM broadcast the WFM mode. Set aside: stereo and RDS, which may come if a need shows up, and Opus, still kept for mobile links that drop out. |
| 2026-11-14 | Recording, answering open question 1, as the owner chose: Radiolack records the audio it plays and the receiver's raw I/Q, each started and stopped by a button on every interface, paired devices included, as they start scans. Both may run at once; neither runs at start, and whether one runs is never saved. Audio goes to WAV files, 16-bit mono at the audio rate. I/Q goes to SigMF recordings: a `.sigmf-data` file of the receiver's 8-bit samples as they come, before the DC removal, and a `.sigmf-meta` file with the sample rate, the centre frequency, the start time and the receiver, which other programs read (GNU Radio, Inspectrum, SDRangel) and which has no size limit, whereas WAV stops at 4 GiB, 15 minutes of I/Q at 2.4 MS/s. A retune adds a capture to the I/Q recording's metadata; a new sample rate or another source ends that recording, and a new audio rate, into or out of WFM, ends the audio's. The files, named after their start time (UTC), frequency and mode, go to the `recordings` folder of `$XDG_DATA_HOME/radiolack` (by default `~/.local/share/radiolack`), readable by the user only, never to the settings folder, which stays small. A Recordings list on every interface gives each file's length and size, with Download, which serves only the files it lists, and Delete, which waits for a second press. A recording stops when its disk's free space falls under 2 GiB, as the status line then says: raw I/Q fills 17 GB per hour at 2.4 MS/s. The simulated band is never recorded, as for the observations. This replaces the repository's rule against recording audio and raw I/Q; transcriptions stay out of scope. With the recordings, README.md warns that local law may forbid recording or disclosing what some services carry. Set aside: recording only while the squelch is open, a recording started at start, and an I/Q recording played as a source, which may come later. |
| 2026-11-14 | v3's order, each pull request with its documentation and tests: this design; WFM; `--scan`; remote access that follows the addresses; the service's unit and the package's scripts; recording audio, with the Recordings list; recording I/Q. The tests need no receiver: WFM on synthetic signals, `--scan` on the simulated band and against the fake rtl_tcp, the addresses through a stand-in for the list of addresses, the recordings from the fake rtl_tcp into temporary folders, and the unit through `systemd-analyze verify` and lintian in CI. The sandbox, the start at boot and the restart after an upgrade are checked on the owner's computer. |
| 2026-11-14 | Recording the audio, v3's fifth pull request, as the owner chose: a Record panel of its own, between Scanners and Settings, with Record audio and the Recordings list, and a dot on its toolbar button while a recording runs. A recording goes on without any interface, like a scan, until an interface stops it, and stops at the WAV limit of 4 GiB, about 49 hours at 12 kHz, rather than going on in a second file. Settings > Recordings, on this computer's interfaces only, as Storage, chooses the folder that the recordings go to, in a text field, as a browser does not give the path of a folder chosen in its dialog: the folder must exist and Radiolack must be able to write into it, it changes only while nothing records, the recordings made before stay where they are, and the list, Download and Delete follow the folder in use, which is saved with the settings. In the desktop window, Download saves the file in the user's Downloads folder (xdg-user-dirs) without asking, adding " (2)" and so on to a name already there, as browsers do, and the panel says where it went; a browser, a paired device's included, saves it as any download. Set aside: a dialog that asks where each download goes, which the window would have to draw itself, and a recording that goes on in a second file past 4 GiB, which may come if 49 hours fall short. |
| 2026-11-15 | Antenna length, as the owner chose after trying it in the interface: a discreet λ beside the VFO's frequency, faint, brighter under the pointer and faded with the toolbar when idle, whose tooltip names it, opens a modal dialog with the lengths of an antenna for the frequency the VFO shows: the wavelength, a half-wave dipole, end to end and for each arm, and a quarter-wave vertical with its radials, which the classic formula cuts to the radiator's length. They are lengths to cut, 5% shorter than the free-space wavelength gives (143/f metres for a dipole, f in MHz), in the metric unit that fits them and to 3 significant digits, as more would claim a precision that the conductor, its height and what stands near it take away; a note says to cut a little longer and trim, and that listening needs no resonant antenna. The dialog follows the VFO, such as when a scan or another interface moves it, and keeps the keys while open: nothing tunes behind it, and Escape closes it alone. On a touch screen, which shows no tooltip, the icon takes a 40 px target past the digits, which a tap still edits, and the dialog explains itself. The interface computes the lengths: neither the engine nor the protocol changes. Set aside: a popover anchored to the icon, lighter but cramped on a phone; an antenna drawn as the icon (a Y, a ground plane, or the schematic symbol, which reads as a filter); the theoretical lengths beside those to cut; a 5/8-wave vertical, whose length means nothing without its matching coil; the receiver's centre frequency; and feet. |
| 2026-11-15 | Visual identity, as the owner chose from ten marks and twenty italic typefaces: the Peak, a signal's trace that rises from a flat floor to a sharp peak, and the name in Saira Italic, weight 600 and width 112.5 (The Saira Project Authors, SIL Open Font License 1.1). The name is drawn as outlines, from a copy of the font pinned to a commit of Google Fonts' repository, so that no font ships with Radiolack or loads in its interface, whose Content-Security-Policy stays as it is. Colour stays in the icons, the Peak in the interface's blue on a dark tile: the favicon, the Home Screen icon of an iPhone or iPad, the menu entry's and the window's icon, and the social preview that the owner uploads in the repository's settings on GitHub. Beside the name, the Peak and the name take the text's colour, light on dark and dark on light: in the interface's top-left corner, as discreet as the name was, on the pairing page, and in README.md's header, which follows GitHub's light or dark theme. `packaging/identity.py` draws every file, and the tests check that the copies agree. Set aside: the nine other marks; the first, upright typeface, too plain, and the nineteen other italics; colour beside the name. |
| 2026-11-15 | One menu, as the owner chose from five mock-ups and then approved its contents: the program's name leaves the interface, so that nothing pushes the frequency down in a narrow window, and keeps the window's title, the menu entry and the icon; every setting goes behind one icon, without a label or a search, while the spectrum, the frequency readout and the waterfall stay exactly as visible. With a mouse the icon is a square of 34 by 32 px in the top left corner at every width; the readout stays centred on the first line above 420 px and follows the icon below. The menu is a card 640 px wide from under the readout to the window's foot, the list of menus beside the menu chosen; at 600 px and below it takes one column, the list, then the menu with an arrow back. On a touch screen the icon is a round button of 52 px between the step buttons, the speaker moves to the top right, and at 760 px and below the readout moves left and the menu rises from the bottom. The icon opens the last menu shown, or the list in one column, and a dot on it says that a recording runs, in red, or the memory scan or the sweep, in green. Escape, a click outside and the close button close the menu, which keeps the views from the pointer while it shows; the keys 1 to 7 open each menu, or close the one that shows, except in a field or with Ctrl, Alt or Meta. Seven menus, in this order: Radio, Bookmarks, Scan, Record, then Receiver, Display and Settings; only Scan has tabs: Signals (formerly Peaks), Sweep and History. Bookmarks merges the bookmarks' list with the memory scan's: each row ticks its bookmark for the scan, a click on it tunes there with its mode, and Edit renames or removes it; the band plan's ranges follow, and the memory scan's controls stay at the foot. Add opens the new bookmark with its name selected, ready to type over, wherever the engine's order puts it. The recordings folder moves from Settings to Record, on this computer's interfaces only. Display starts with the spectrum's height, and Overlays becomes On the spectrum; Settings ends with the version that runs. The S-meter sets the squelch: a notch of the wheel over it moves the threshold 1 dB, up raising it, and a click or a tap on its bar sets the threshold at that point of the meter's scale, both within the threshold's range; either turns the automatic threshold off, the wheel starting from it. Thirteen controls that did nothing leave with their state: CTCSS, the AGC choice, noise reduction, the notch and the noise blanker, the SoapySDR and I/Q file sources, antenna power, FFT size, window and refresh rate, the 6 m to 23 cm band buttons and Import; each comes back with the feature it needs. The engine, the server and the protocol do not change, and the interfaces' preferences save no menu or tab. The menu replaces the mock-up's toolbar and panels; the mock-up stays the reference for the views' style. Set aside: the four other designs, a label beside the icon, and a search in the menu. |
| 2026-11-15 | Keep the screen on while listening leaves Settings with its state, at the owner's request once the menu was merged: it did nothing, and listening on the iPhone needs no wake lock (2026-11-12). |
| 2026-11-15 | Problem reports, which the owner asked for after the desktop window froze when WebKitGTK crashed: Settings > Report a problem, on this computer's interfaces, shows a report of what Radiolack runs on, the receiver's kind and state and its latest 50 warnings and errors, which the engine keeps in memory from its start, with the home folder written `~`; the user reads it, then opens GitHub's page for a new issue with it, in their own web browser, where they describe the problem and submit it, or copies it. Radiolack sends nothing: an automatic report, which the owner first suggested as an option in Settings, would need a token in a public program, which anyone could take to write on GitHub, or a relay server to run, and would send what the user has not seen. The report leaves out the receiver's address and frequency; the issue's address leaves out the oldest messages to stay under the length GitHub accepts. Set aside: automatic sending, a crash collector, and an editable report in the interface, as GitHub's page is where the user writes. |
| 2026-11-16 | About, as the owner asked and chose: an eighth menu, last after a rule, with the key 8 and an "i" in a circle for its icon. It shows the version that runs on every interface, remote devices included, which the hello now carries (protocol version 6 still: an older page ignores the field); on this computer's interfaces, the updates and Report a problem, which leave Settings; Suggest an idea and Radiolack on GitHub, which open GitHub's page for a new issue and the project's page in the user's web browser, where posting needs a GitHub account; and a Legal line, the copyright, the licence and no warranty, with a Legal notice button. The notice opens in a modal dialog on every interface, and README.md repeats it word for word, which a test checks: licence, no warranty, limitation of liability, the user's responsibility under the law that applies to them, guidance that is not a reference, equipment and safety, other people's communications and data, remote access, privacy, third parties, and the rights that the law keeps. It names no country, authority or law, so as to hold wherever Radiolack is used, keeps the copyright with OGD09, and does not say that Radiolack only receives, as the owner means to transmit once licensed, which still needs the decision of its own of 2026-11-08; it explains the licence and adds no condition to it. The desktop window opens Radiolack's pages on GitHub (`PROJECT_URL`) in the user's web browser, and no other page, where it opened the page for a new issue alone. Settings keeps the fade, the storage, remote access and the gestures and keys. Set aside: Help as the name, while the shortcuts stay in Settings; What's new, until the release notes list the changes; GitHub Discussions and issue templates; a restart button; the logo in About; an acceptance at first start, which the GPL does not ask for; a governing law; and an email address in the copyright, which would stay public in the history. |
| 2026-11-16 | Coverage and precision, as the owner asked: explore shortwave, cover 0 Hz to 10 GHz with a precise band plan, and tune to the hertz. It is the next milestone, and brings shortwave forward from "Receivers and bands", which waited for the public release (2026-11-14). Three things stay apart: what the software shows and stores, what the receiver in use reaches, and how true a frequency is. The limits found in the code, what the receivers allow, each pull request's rules and the limits that remain are in [`coverage-and-precision.md`](coverage-and-precision.md). Neither the saved files' format version nor the protocol's changes: frequencies were whole hertz already, and every new field is one that an older Radiolack or page ignores. |
| 2026-11-16 | Shortwave with an RTL-SDR, as the owner left to the design, for experts and beginners alike: a setting of each receiver chooses direct sampling on the Q or the I input, which Radiolack switches by itself below the tuner's range and which the owner's RTL-SDR Blog V3 has; a tuner that covers shortwave (RTL-SDR Blog V4), which cannot be checked without one; and a converter in front of the receiver, an upconverter or an LNB, by its oscillator's frequency, the only way above the tuner with a dongle. Direct sampling mirrors above 14.4 MHz, has no gain control and starts near 500 kHz on a V3. The RTL2832's own AGC and a converter that mirrors the spectrum come with them. The 240 and 300 kS/s sample rates join the list: 29 Hz per bin at 240 kS/s, where WFM plays nothing. |
| 2026-11-16 | Antenna power (bias tee), as the owner chose: a setting of the receiver, on every interface, turned on by a second press, never saved, off at each start unless `--bias-tee` is given, as `--remote` and `--scan` do for theirs, and turned off when Radiolack closes the receiver. Set aside: always off at start, which would leave an active antenna without power after a restart. |
| 2026-11-16 | The view visits the whole band plan whatever the receiver, as the owner asked: from 0 Hz to the plan's end, with every source, the simulated band included. Beyond the receiver's reach nothing is measured and nothing tunes: a click, a typed frequency or a bookmark there leaves the VFO where it is and says why. This replaces, in the decision of 2026-11-13, the view of ten spans at most with its centre within the receiver's reach, the simulated band's view kept within its span, and tuning to the nearest frequency within reach. |
| 2026-11-16 | Tuning to the hertz, as the owner chose: 1 Hz everywhere, which the engine already kept; the interface stops rounding. Frequencies show with as many decimals as they have; a typed frequency takes k, M and G; a bookmark's frequency is edited; dragging a digit of the readout changes it, the touch screen's wheel; steps go from 1 Hz to 100 kHz. The Automatic step follows the zoom, from 100 kHz down to 1 Hz by decades of the view's width, and is the channel spacing where the band plan gives one and the view shows two channels or more: the owner chose this over modifier keys, which a study found down to two free ones, Shift and Ctrl with Shift, as Ctrl with the wheel zooms and Alt belongs to browsers. Shift still multiplies the step by ten. Set aside for good: tuning below one hertz, which no receiver in scope holds. |
| 2026-11-16 | Accuracy, as the owner chose: the frequency correction takes hundredths of ppm, its whole part by the receiver as before and the rest by Radiolack, which scales the frequency it asks for; a Calibrate tool measures the strongest carrier of the VFO's channel to about a hertz and computes the correction from its true frequency, which the user types. The tuner's PLL adds an error of its own, fixed for each centre frequency, read from the driver's code and never measured (up to about 175 Hz near 145 MHz with the owner's drivers, none in direct sampling): it is measured on the owner's receiver first, by a rule fixed beforehand, and corrected only if the measure says so. |
| 2026-11-16 | The band plan becomes a detailed guide, still not a legal reference, as the owner chose: from 0 Hz to 10.5 GHz, which keeps the 3 cm amateur band whole, for Europe as before, with two new layers, named channels (CB, PMR446, maritime VHF and others that a regulation or a convention numbers) and known frequencies (distress, time signals, amateur conventions and others that are public and stable), on the one strip, which shows them as the zoom gives room, and in the line under the frequency. It is written by hand from the primary documents, with names of Radiolack's own, nothing copied from another program or extracted in bulk from a database, and read a second time against its sources. This replaces "simplified" in the decision of 2026-11-09 and in AGENTS.md's rule, and "9 kHz to 6.425 GHz". Set aside: a strip of two rows, and a table of every allocation by service. |
| 2026-11-16 | The milestones up to v4, in this order, as the owner chose, each designed now in [`later-milestones.md`](later-milestones.md), with a spike first wherever a choice needs a measure, and the rule that reads its result fixed beforehand: Any receiver (SoapySDR, for the owner's HackRF One, with an overall gain and one per stage, and only the local USB drivers searched, so that no search reaches the network); Listening tools (a zoom that goes on into a fine spectrum of the VFO's channel, which the owner chose over an inset, synchronous AM, an automatic notch, a noise blanker); Automatic calibration (on the standard-frequency stations of the band plan, on demand); Band plans for other regions (the Americas, Asia-Pacific and France, the region being the engine's setting); Several receivers at once (each interface shows one, the others go on scanning and recording); DRM; Logarithmic overview (a bar that shows the whole plan, which the owner chose over a logarithmic axis for every view). The owner asked for all of them to be planned rather than set aside. Transmitting stays out, by the decision of 2026-11-08: with a HackRF, which can transmit, Radiolack opens reception only. |
| 2026-11-16 | DRM may bring a compiled component, as the owner chose, since its decoding is too heavy for Python alone. It ships as a second, architecture-specific package, `radiolack-drm`, so that the main package stays independent of the architecture, built as it is and reproducible. The milestone starts with a spike on the audio codings' libraries and licences and on real-time decoding, and closes on its report if either fails. |
| 2026-11-16 | The tuner's PLL, after its measure (spike 6), as the owner chose: the grid and the compensation. The measure found the error, 203 Hz across centre frequencies 48 kHz apart, as the driver's older computation predicts within 0.13 Hz. Radiolack places the tuner's oscillator on multiples of 112.5 kHz, where that error is the same at every centre frequency, and takes it off once it knows which of the driver's two computations runs: a setting of each receiver, which Calibrate identifies by a short measure and checks again at each calibration. Pull request 14 of Coverage and precision becomes two, 14a and 14b ([`coverage-and-precision.md`](coverage-and-precision.md)). |
| 2026-11-16 | The listening tools' spike (spike 8), as the owner chose: each of the four tools may add 1.5% of one core, as the planning session set the shares of the 6% they may add together; a tool over its share is reworked once, and a tool still over it is kept, its measured cost documented, rather than set aside or brought back to the owner. |
| 2026-11-18 | Any receiver starts now, before the milestones that need no hardware, and the owner's SDRplay RSPdx-R2, received the next day, is the first device checked after the V3; the HackRF One follows in January. On shortwave the V3's direct sampling on the owner's small loop left every station in hiss (the listening tools' check that day): a receiver made for shortwave is what improves it, and Radiolack reads none but RTL-SDRs until this milestone. SDRplay's closed library stays the user's to install ([`later-milestones.md`](later-milestones.md), section 1). |
| 2026-11-18 | SoapySDR's packages are suggested, never recommended, as the owner chose: the Debian package's `Suggests` names `python3-soapysdr` and the drivers' modules that Debian 12 and 13 and Ubuntu 24.04 and 26.04 all have under the same name, read in their package indexes that day, and its `Recommends` stays `rtl-sdr` alone. Measured on Debian 12: `libsoapysdr0.8` recommends `soapysdr0.8-module-all`, so that with apt's default a recommended `python3-soapysdr` would install every SoapySDR module at each install and upgrade of Radiolack, about 33 packages and 50 MB beyond Radiolack's own dependencies, SoapyRemote's module and UHD among them, against 2 packages and 2 MB for `python3-soapysdr` without that chain. The Receiver menu and `--soapy` already name the package when it is missing. A suggested name that a system lacks is harmless, apt ignoring it, so CI does not check the names on each system, which a test pins instead. This replaces `Recommends: python3-soapysdr` and the names' check in `package.yml` in [`later-milestones.md`](later-milestones.md), section 1. |
| 2026-11-19 | The signals scan, as the owner chose after the sweep's acceptance, where the sweep found the signals across a range but listened to none: it listens to every active signal of the span in turn, not only the strongest, with the VFO alone, never tuning the receiver. The signal that waited longest goes first, one never tuned to before the others, so that none is left out while several are on the air; it stays while the squelch is open and the resume time after, and leaves after the longest listening time (10 s by default, from 2 to 60 s) when another signal waits. The VFO lands on the frequency the list shows, in the band plan's mode, which the engine now reads as the interface does (`bandplan.py`), and the list marks the signal it listens to. Tuning by hand stops it, and `--scan signals` starts it at start. One VFO hears one signal at a time: a short transmission may end before its turn, the list and the History keeping it all the same. |
| 2026-11-20 | The detection threshold shows in the Sweep tab too, as the owner chose, where the sweep kept weak peaks that look like noise: one setting, the Signals tab's, which either slider changes, not a threshold of the sweep's own (2026-11-12), and its range widens from 6-30 dB to 6-50 dB so that only strong signals may be kept. An absolute level in dBFS was set aside: uncalibrated, it would move with the gain. |
| 2026-11-20 | The range scan, as the owner chose after 0.18.0, who did not see the difference between the sweep and the signals scan: one scan across a range replaces both, "Stop to listen" on or off, a range within the receiver's span never tuning it; a number of passes, 1 to 99, or endless; each scan kept under a name with the channels it found, until deleted, in the scan's tab. The Signals tab keeps detection alone; the memory scan and the History stay. Designed in [`range-scan.md`](range-scan.md). |
| 2026-11-20 | Bookmark categories, as the owner chose after 0.19.0: categories that the owner makes, one level deep, named "Category", a bookmark in one at most, uncategorized ones first; dragging a bookmark onto a category asks Confirm or Cancel, which the owner chose over an Undo; Edit's Category choice and a Select mode move them without dragging, on the iPhone and from the keyboard; a category's box ticks its bookmarks for the memory scan; removing a category keeps its bookmarks. `bookmarks.json` keeps its bookmarks as they are and lists the categories beside them, so that an older Radiolack loses the categories, not the bookmarks. Set aside: categories within categories, categories from the band plan, a bookmark in several categories, a manual order, and dragging on a touch screen. Designed in [`bookmark-categories.md`](bookmark-categories.md). |
| 2026-11-21 | France's band plan takes the national table of frequency allocations' facts alone, as the owner chose: the ANFR's terms allow its table reproduced only whole and unchanged, while French law on public information (the CRPA) lets it be reused with its source and date, its meaning kept; the plan takes its edges and services, as it takes the Radio Regulations', names them in Radiolack's own words and names the table with its edition and address, never reproducing it. Set aside: stopping the pull request, which the milestone's design allowed. |
| 2026-11-22 | The Receiver menu lists the RTL-SDR receivers plugged in, one entry each, as the owner asked with two dongles on one computer, before the several receivers' engine split: read from Linux's sysfs (`/sys/bus/usb/devices`: the IDs in librtlsdr's table, the product, manufacturer and serial strings, the drivers bound), never by opening a receiver (no librtlsdr, rtl_test, rtl_eeprom, rtl_tcp or SoapySDR call), each time the menu shows and every 2 s while it shows, as a native list gives no event as it opens, never otherwise. The list is an answer to the asking interface (the `rtl_devices` message, protocol 6 unchanged: additive), not a state sent to every client, so that nothing reads sysfs unasked; remote clients may list and choose, as they may switch receivers. Choosing one opens it by its serial number through rtl_tcp's `-d`, its settings kept under it; the first time the only receiver plugged in is chosen, it starts from those kept under index 0, which were its own; with several, an index's settings stay with the index, as which receiver it named cannot be known. rtl_tcp reads `-d` as an index first (C's strtol in base 0), then as a serial number, in librtlsdr's order, which need not be sysfs's: receivers that share a serial number, or whose serial number reads as an index (`00000001` with two plugged in), stay listed but cannot be chosen, and the menu and README say to give each its own serial number with `rtl_eeprom -s`, the owner's action, rather than Radiolack guessing an index. A receiver held by a program (`usbfs`) or the DVB driver stays listed, saying so; the receiver in use stays listed when not found. Where nothing can be chosen, or without sysfs, "RTL-SDR · this computer" opens the receiver used last, as before. The several receivers' Receiver menu (its pull request 4) builds on this list. |
| 2026-11-22 | Several receivers at once: each radio added runs in a process of its own, as the owner chose after spike 9, which found two radios in one process at the limit on the owner's laptop and four over the processor's limit on the computer next to the receivers, while two radios in a process each ran as one alone does. In its design the first radio stays in Radiolack's process, so that one receiver costs what it did; Radiolack's process keeps what the radios share and the clients, and relays the children's states, frames and audio (later-milestones.md, section 5, Processes). The milestone's "Done when" takes the receivers at hand, the HackRF being away: on the owner's laptop, the Nooelec's memory scan on 2 m while a second interface listens on the V3, two interfaces showing both, a restart bringing both back; the iPhone is the owner's to check, as remote access is never turned on on the owner's network for a check. |
| 2026-11-22 | The Receivers menu, as the owner chose among four mock-ups after 0.25.0, who could not tell which receiver was active: one card per receiver, with its number, its device's name and serial number, its state and the scan or recordings that run on it, the one this window shows framed and "Shown here", the others with "Show here"; under them an "Add a receiver" row that opens the devices to add from. Every action is a button, never a list that acts when it changes. The settings of the receiver shown follow, headed with its number and device, grouped under Device ("Change device…" and Remove), Tuning, Gain, Input and Advanced. The interface says receiver where it said radio, the Radio menu (mode, squelch) excepted, while the protocol keeps its names; with several receivers, a chip beside the frequency names the one shown and opens the menu. The centre frequency shows on the shown receiver's card alone, the radios message being unchanged; a name the owner gives each device is left to a pull request of its own, as it needs storage and a protocol change. |
| 2026-11-22 | The devices' names, as the owner asked after the Receivers menu: a name of 40 characters at most, without control characters, given under Device and kept per device in settings.json (an RTL-SDR's serial number or index, a SoapySDR device's driver and serial number, an rtl_tcp server's address), 64 names at most, unreadable entries left out; the cards, the chip and the device lists show it in place of the device's own, and an empty name gives that back. Each card shows its own receiver's centre frequency. Both are additive fields of the radios message and a `rename` field of the `radio` message, so protocol 6 stays. Remote clients may name devices, as they may add, remove and edit bookmarks: a name changes no receiver and opens nothing. |
| 2026-11-23 | The Mode and filter panel, as the owner chose among five mock-ups, to change the mode without opening the menu: the mode and the filter width under the frequency become buttons that open a panel under them, or rising from the bottom edge at 600 px and below, with the modes by family (FM: NFM and WFM; AM: AM and SAM; Sideband: USB and LSB; Morse: CW), the band plan's mode at the VFO marked "plan", the filter width with Narrow, Normal and Wide (0.6 times, once and 1.5 times the width the mode opens with, on its step and within its limits) and the band plan's box, the Radio menu's own setting. A mode chosen keeps the panel open for its width; Escape or a press outside closes it, without tuning, over a scrim that keeps the views from the pointer while it shows. The Radio menu keeps its mode and filter width, and the M key its next mode; the engine, the server and the protocol do not change. Set aside: a list with a line per mode, the Radio menu's row unfolding in place, arrows on each side of the mode, and the seven modes always shown. |
| 2026-11-23 | The volume at hand, as the owner chose among three mock-ups, to mute and set the volume without opening the menu: the speaker, until then for touch input alone, shows with a mouse too, in the top right corner as the menu's icon is in the top left one, or under that icon in a window 420 px wide or less, with a mouse, which leaves the frequency its width. A short press mutes or unmutes, as before; a press dragged up or down sets the volume, 1% per 1.6 px, the whole range along the 160 px gauge that shows under the speaker while the volume changes; a notch of the wheel over it, and its Up and Down arrow keys, move the volume 5%, on a grid of 5. Brought down to 0 by such a gesture, unmuting brings back the volume the gesture began from. The volume stays the Radio menu's setting, saved with each interface's preferences; the engine, the server and the protocol do not change. Set aside: a vertical slider that a press opens, and a slider always shown beside the speaker. |
| 2026-11-23 | The waterfall's time scale, as the owner chose among three mock-ups, its handle on the waterfall's right edge rather than the left, where the timestamps run: a drag up or down, the wheel (15% a notch) or the arrow keys set the time the waterfall's height shows, from 10 s to 20 min, continuously, a double click bringing back the default 25 lines a second, and Display's Speed becomes Time shown, on a logarithmic slider over the same reach. The preference stays the speed in lines a second, so that saved ones still apply and a taller window shows more time, as before. While the time changes, the waterfall stretches its lines on the graphics card; once the gesture ends (the wheel's 0.4 s after its last notch), each spectrum's history is drawn again at the new speed, each new line taking the highest code of the lines it replaces, with the newest's time and centre, and a shorter time after a longer one leaves the past as coarse as it was (owner's choice). A line that spans four frames or more keeps the highest power of each bin among them, so that a slow waterfall keeps brief signals (owner's choice); a faster one keeps their mean, as lines of one and two frames striped the noise by about 2 dB with the highest. The timestamps take the shortest step of 10 s, 15 s, 30 s, 1, 2, 5 and 10 min that leaves 40 px between two. The engine, the server and the protocol do not change. Set aside: a chip with a list of six durations, and three buttons always shown. |
| 2026-12-02 | The allocator's thresholds, on the owner's yes after a performance audit: as they start, Radiolack's process and each radio's have glibc's allocator keep the memory that the engine's blocks free (allocator.py), by its mapping threshold, 16 MiB, and its trim threshold, 64 MiB, set through `mallopt`, both or neither, as either alone makes more page faults than neither, and never where the environment sets glibc's allocator itself. Left to itself, the allocator handed each block's arrays back to the system and took them again: about 900 page faults a block at 2.4 MS/s and 2,800 at 8 MS/s. Measured on the owner's laptop, each rate in a process of its own, back to back, the engine's block takes 13.8% of one core at 2.4 MS/s instead of 19.6%, and 32% at 8 MS/s instead of 46%; Radiolack's process, with one NFM listener on a stand-in rtl_tcp at 2.4 MS/s (`tools/measure_radios.py`, two measures each, in turn), takes 20.4 and 20.8% of one core instead of 35.1 and 29.4%, with 2 page faults a second instead of 24,000 to 25,000, and holds 2 to 3 MB more; back to back the engine alone holds 8 MB more at 2.4 MS/s and 25 to 30 MB at 8 MS/s. The thresholds stand above what a block needs at 8 MS/s, the highest rate offered, where its largest array lies between 4 and 8 MiB and it frees about 19 MiB at once: 8 MiB and 24 MiB were the smallest of those tried that left no page fault there. `tools/measure_rates.py` had not shown the loss, as it measures several rates in one process: the larger rates' arrays raise glibc's own thresholds for the smaller ones, 14.6% at 2.4 MS/s where a process of that rate alone took 19.6%; a Radiolack process reads one receiver. The measuring tools now set the allocator as Radiolack does. With it, the rtl_tcp client computes its samples from rtl_tcp's bytes instead of looking them up in a table of the 256 values: about 0.15 ms a block instead of 0.4 ms, in the event loop's thread, for the same values. Set aside: work arrays kept in each filter, more code for part of a block's arrays. |
| 2026-12-03 | Double precision in the filters and the display spectrum, on the owner's yes after the performance audit: `dsp.FftFilter` gathers the segments of the samples it remembers and of the new ones straight into one array in double precision, which NumPy 2 transforms in place, instead of first joining them into a copy of the whole block, transformed in single precision, and keeps a copy of what waits for the next call rather than a view of that copy; the display spectrum's window is in double precision, and with it its FFTs. NumPy 2 computes an FFT in single precision 25 to 33% slower than in double: 1.31 ms instead of 0.98 for the 16 segments of 6,400 samples of the front filter at 2.4 MS/s. Measured on the owner's laptop, main's filters and window and these in one process, block by block in turn, two runs of 600 blocks each, as runs in processes of their own, in turn, varied by up to a third from one to the next there: the engine's block takes 16% less processor time at 2.4 MS/s in NFM (2.9 and 3.6 ms instead of 3.5 and 4.3, about 2 points of one core), 14% less in WFM (5.9 ms instead of 6.9), 10% less with SAM, the notch, the blanker and the fine spectrum together, and 17% less at 8 MS/s in NFM (7.7 and 8.0 ms instead of 9.3 and 9.5, about 5 points of one core); the process holds 2.5 MB less at 2.4 MS/s and 4.7 MB less at 8 MS/s. Over 30 blocks of each, the display codes were the same, the audio within 1 of 32,767, the channel level within 2e-7 dB, the squelch and the signals found the same, and 4 of 73,728 codes of the fine spectrum one step apart. NumPy 1, Debian 12's and Ubuntu 24.04's, computes FFTs in double precision whatever the samples: there the change saves the copy of the block alone, not measured. The output stays in single precision, as the samples. Left as they were: the FFTs of the fine spectrum's frames and of SAM's search, about ten a second each. Set aside: SciPy's FFTs, 1.6 times as fast as NumPy's in double precision, a dependency more for about a tenth of a block. |
| 2026-12-03 | Plugins, designed with the owner one question at a time ([`plugins.md`](plugins.md)): decoders that Radiolack ships, each tied to the band plan's entries where its signals live. They are Radiolack's own Python code, in the repository only, which keeps the decision of 2026-11-08: no decoder of another project runs beside Radiolack, while code under a licence that fits may be ported into it. Three levels, all designed now: a plugin decodes what Radiolack already receives, takes a whole receiver that the user reserves for it, or takes one at set times, the last built with the satellite plugin. The band plan names the plugin of each entry; a discreet button suggests it when the VFO or the span covers the entry, and starting by itself there is an option of each plugin, off by default. Everything works offline; the map's online tiles and the satellites' orbital elements are options, off by default, which only this computer changes, and feeding community sites is left out. What is decoded is the user's responsibility: everything feasible in the clear, never a decryption, the plugins of private correspondence keeping defaults of their own. The interface gets a design of its own, with mock-ups, before any implementation. ADS-B comes first, after a spike on its decoding cost; the milestone comes after DRM and before v4. |
| 2026-12-03 | The plugins' interface, as the owner chose on clickable mock-ups, one question at a time ([`plugins.md`](plugins.md), Interface). While no plugin runs, nothing changes. The running plugins' tabs live in a pane beside the spectrum and waterfall, in the same window, with a divider to drag, a button that gives the pane the whole window and an arrow that folds it into a handle under the speaker, which counts the results; on an iPhone the handle opens the results full screen and "‹ Spectrum" goes back, one view at a time. Decode, a menu entry after Record (key 5, Receivers to About moving to keys 6 to 9), is a launcher: each plugin's state, Start… with the receiver to use and what happens to it, Show, Stop and "Start by itself", the plugins of private correspondence apart without that box, and at its foot the antenna's position and the online tiles, which this computer alone sets. A plugin's own settings live in its tab, a panel over its results, a sheet on an iPhone, with Stop in the tab's head: an exception to the decision of 2026-11-15, every setting behind the one menu icon. On the computer, ⧉ opens the shown plugin alone in a window of its own, a second window of the application or a browser window, its results alone, and the pane folds: one window per plugin, which Stop closes, none on an iPhone. The suggestion's button under the frequency starts APRS or ISM at the first press, as they take neither the receiver nor the VFO, while ADS-B opens a card that offers to decode while listening or to reserve the receiver; once the plugin runs, the button becomes its chip with a green dot, and a switch in Decode, on by default, turns the suggestions off on each device. A reserved receiver shows as one that does not tune: the VFO within the span, beyond it hatched, refusals naming the plugin, and the plugin's chip with an amber lock, whose card says what the reservation holds, with Show and Release, and which pulses at a refused gesture while the status line says why for 6 s; its card in Receivers carries the plugin's tag and Release. On a touch screen, ADS-B's map takes a pinch, a drag, a double tap and a tap that chooses an aircraft, a short list asking which when several lie under the finger, and keeps +, − and back to the antenna always shown, so that one finger does everything (WCAG 2.5.1). Set aside: a tab bar along the top and a rail at the side; every setting in Decode; the whole pane moving into a window; a card at every press of the suggestion; a bar over the waterfall for a reserved receiver; a map without buttons on touch screens. |
| 2026-12-04 | The plugins' spike settled, on the owner's yes after its measure ([Spike 11 result](#spike-11-result-2026-12-03)): its first rule reads the work, back to back, as spike 7 decided, and no longer the paced share, which on a processor that slows down between blocks measures the processor; its second rule asks 95% of the frames 15 dB over the noise at 2.4 MS/s, 12 dB being out of reach there for a decoder of the magnitudes, a half bit spanning 1.2 samples. Both pass: 8.2 and 6.0% of one core, 98.7% of the frames. ADS-B takes 2.4 MS/s, and 3.2 MS/s where a receiver keeps that rate without losing samples, which finds 98.3% at 12 dB; 2 MS/s is out. ADS-B's first step corrects one bit of an extended squitter, within the spike's limits, which the design had left for later; the decoder stays Python, without a compiled part. |
| 2026-12-04 | The plugins' core ([`plugins.md`](plugins.md), Pull requests, 4), on the owner's yes to its outline, with three departures from the design's list: its inputs are the live ones alone, the VFO's audio, a channel of the span and the whole receiver, the recordings coming with the satellite, the first plugin that needs them; the results cross the protocol already, entities and messages, at most once a second and only to the interfaces that follow them, their views coming with the pane; `--decode` comes with ADS-B, the first plugin it can start. `PLUGINS` stays empty until ADS-B; a plugin made for the tests, which never ships, exercises each input. |
| 2026-12-04 | Reserved receivers ([`plugins.md`](plugins.md), Pull requests, 5) in two halves, on the owner's yes: the engine and the protocol first, then ADS-B, then how the interface shows them, whose chip's lock and card move to the pane (7). A plugin's reservation names its centre frequency and its rates, the preferred first; the radio refuses, from every interface, whatever would move a reserved receiver, naming the plugin, and brings the receiver and the VFO back at the release, as after a scan. |
| 2026-12-04 | ADS-B, the first plugin ([`plugins.md`](plugins.md), Pull requests, 6, and Where ADS-B stands), on the owner's yes to its outline: DF 17, DF 18's own frames and DF 11; the call sign, the altitude, the airborne position from a pair of frames then near the aircraft's latest one, the velocity and the vertical rate, in aviation's units; surface positions, the position from a single frame near the antenna and Comm-B left for later. One entity per aircraft, kept a minute, and no message. Reserved, it takes 1090 MHz at 2.4 MS/s, or 3.2 MS/s then 2.4 MS/s when its setting asks, as only the owner knows whether a receiver keeps 3.2 MS/s. `--decode PLUGIN` starts plugins on the first radio at start; the service's command stays without it, the owner adding it to the computer next to the receivers. Until the pane, `tools/watch_plugin.py` prints the aircraft from a Radiolack that runs. |
| 2026-12-04 | The reserved receiver in the interface ([`plugins.md`](plugins.md), Pull requests, 5, its second half), after ADS-B, on the owner's word to go on: the receiver drawn as one that does not tune, the refusals named in the status line, the settings that a reservation holds greyed in Receivers, the card's amber tag with Release, the plugins' green tags and the menu dot. Two departures from the design: the scans' and the calibration's buttons are greyed with a note that names the plugin, rather than refused after a press; and Release on another receiver's card takes the `radio` message's new `release`, which the design implied without naming. The plugin's chip and its card stay with the pane (7). |
| 2026-12-04 | The plugins' pane and Decode ([`plugins.md`](plugins.md), Pull requests, 7, and Where the pane stands), on the owner's word, split in two on the owner's choice: 7a, the computer's and remote browsers', then 7b, the iPhone's. The pane shows the plugins of the receiver shown only, on the owner's choice, as the protocol's plugin messages are the radio shown's; Decode says on which receiver another runs, and Show and Start… show that receiver first. Decode takes key 5, the menus after it 6 to 9. The plugins state gains each plugin's `frequency_hz` for Start…'s words. "Start by itself" waits for its own pull request. Fixed with it: a plugin that may reserve its receiver waits, released or passive, while its frequency lies outside the span. |
| 2026-12-05 | The offline map ([`plugins.md`](plugins.md), Pull requests, 8, and Where the map stands), on the owner's word, split in two on the owner's choice: 8a, the data, the antenna's position and the map on the computer and in remote browsers, then 8b, its touch screens. Natural Earth's 1:10m layers, public domain, which the owner allowed to download, reduced by `tools/build_map.py` into about 1.9 MB that ship in `web/`, chosen over 1:50m's coarser coasts near the antenna. The antenna's position is typed in Decode on this computer's interfaces alone, rounded to about a metre, kept in its settings, sent to every interface and never in a problem report. WCAG 2.2's criterion 2.5.7, moving the map without a drag, is met by the table: a press on an aircraft's call sign selects it and centres the map on it, beside +, −, the antenna's button and the arrow keys. ADS-B's position from a single frame near the antenna stays for later: a pair comes within a second or two, and a single frame is wrong beyond 180 NM. |
| 2026-12-05 | The map's touch screens ([`plugins.md`](plugins.md), Pull requests, 8b, and Where the map's touch screens stand), on the owner's word, as designed: Map \| Aircraft on one view, the pinch, the double tap, a tap within a finger's width, the list of six when several aircraft lie under it, and the details at the map's foot on one view. A double tap counts from the first lift to the second press, as phones measure it. |
| 2026-12-06 | APRS, the second plugin, designed with the owner one question at a time ([`plugins.md`](plugins.md), APRS, the second plugin). It listens on a channel of its own within the span, by default, demodulating its FM itself, or on the VFO's audio, as its setting Listen chooses: the owner chose both over the VFO's audio alone, knowing the cost. The channel's frequency is a setting that the band plan in use fills, its lowest APRS entry, until the user or the suggestion gives one; the suggestion shows as soon as the span covers an APRS entry and starts the plugin on that entry's channel, and nothing ever tunes the VFO for it. It reads every APRS format that carries data: positions, uncompressed, compressed and Mic-E, objects and items, messages, status, weather and telemetry. Its stations are drawn on the map with shapes of Radiolack's own, by family of symbols, in metric units. Journals are saved on demand, the rule for every plugin: a button in the tab's head writes the journal into the recordings folder, each plugin in its domain's standard format, one line per frame led by its UTC time, TNC2 for APRS and raw frames for ADS-B; never at start. A spike measures its cost, the packets it finds against the noise, those it should not find and what the squelch loses, its rules settled with the design. Set aside: the VFO's audio alone; the plan's entry chosen anew without a setting; the plugin knowing 144.800 MHz; another's icons; journals in memory alone, or written whenever a plugin runs; one JSON format for every plugin. |
| 2026-12-06 | APRS's spike ([`plugins.md`](plugins.md), Its spike's result), on the owner's yes after its measure: its four rules pass at the first measure, and the decoder stays Python. The ISS's Doppler, up to 3.5 kHz, needs a channel wider than 12.5 kHz: the channel's width becomes a setting, 12.5 kHz by default and 20 kHz when the suggestion starts APRS on a satellite's entry, which keeps its `decoder`. Set aside: no ISS until the satellites' step; 20 kHz always, about 2 dB lost on every station on the ground. |
| 2026-12-06 | The maps' online backgrounds ([`plugins.md`](plugins.md), Where the online backgrounds stand), brought forward from after the plugins on the owner's word, in two pull requests: first OpenStreetMap and a custom tile server, which the owner wanted at once for providers such as Esri and for other plugins; then a file of raster tiles on disk (MBTiles), for a computer without the Internet, which the owner asked for after it was first set aside. Natural Earth stays the default, offline. Chosen in Decode's Map part from this computer alone; Radiolack fetches the tiles, only those in view, honouring their caching headers, keeps them in a cache of 200 MiB and serves them to every interface, remote devices included, which never reach the tile server, under OpenStreetMap's tile usage policy, read again that day, for every server. A custom server's address, which may hold a key, stays on this computer: never on a remote device, in the log or a problem report. The tiles are dimmed under the aircraft. Set aside: a server's subdomains and other placeholders; a vector file, which would need a renderer of its own. |
| 2026-12-06 | The tile file, the backgrounds' second pull request ([`plugins.md`](plugins.md), Where the online backgrounds stand), on the owner's word: an MBTiles file of PNG, JPEG or WebP tiles, Tile file (offline) in Decode's Background, by its full path typed on this computer, as the recordings folder is, since a browser's file picker gives no path. Read through SQLite, from Python's standard library, read only, when chosen and at each start; its attribution from its metadata, else its name, else the file's; its zooms from its tiles. A file that cannot be read when chosen is refused; one that cannot be read at start stays chosen without tiles, Decode saying why. The path stays on this computer, as a custom server's address does; the service's file goes into `/var/lib/radiolack`. Set aside: vector tiles (`pbf`), which would need a renderer of its own; uploading the file through the interface, which a remote device could then do too. |
| 2026-12-06 | The units ([`plugins.md`](plugins.md), Where the units stand), on the owner's word that every unit must be changeable: Decode's Units part chooses the distance (NM, km, mi), the altitude (ft, m), the speed (kt, km/h, mph) and the vertical rate (ft/min, m/s), aviation's by default, and the maps' range rings, Automatic, following the zoom, by default, or a fixed step of 10, 25, 50 or 100 in the distance unit, both of which the owner asked for, or None. Each interface's own, kept with its preferences, without the engine; the interface converts the results by their keys' units, for every plugin, which replaces the metric units first designed for APRS's map. Set aside: a unit per plugin; a step typed freely. |
| 2026-12-06 | The aircraft's shapes ([`plugins.md`](plugins.md), Where the aircraft's shapes stand), on the owner's word that aircraft be drawn by kind: ADS-B carries no model, only the emitter category that the identification message declares, which the plugin now reads, its name for the table and a shape for the map. Radiolack's own drawings: light aircraft, small, large and heavy jets, fast jets, helicopters, gliders, balloons, parachutists, drones, space vehicles, vehicles and obstacles, the arrow for an aircraft without a category. The entity's `shape` field, for the map alone, is shared with every plugin, APRS's stations included. Set aside: the aircraft's model, which needs a database of registrations; radiosondes, which send no ADS-B, a plugin of their own. |
| 2026-12-06 | ADS-B's saved journal ([`plugins.md`](plugins.md), Where ADS-B's journal stands), on the owner's word: every frame that the finder accepts, those that the table leaves out included, each line the journal's UTC time, a space and the frame as AVR writes it (`*8D…;`); cutting the time gives the lines that dump1090's and readsb's raw inputs read. Set aside: bare AVR lines, which lose the time; AVR's `@` timestamp, a receiver's 12 MHz clock rather than a time of day; the table's frames alone. |
| 2026-12-06 | The range rings' colour ([`plugins.md`](plugins.md), Where the rings' colour stands), on the owner's word, a colour to choose with the casing, after the rings could hardly be seen over some online backgrounds: Ring colour, in Decode's Units part, Blue by default, White, Yellow, Orange, Red, Green or Black, each interface's own; over tiles, a casing under each ring and a halo under its label, dark under a light colour and light under Black, so that no choice vanishes; Natural Earth's background keeps the rings as they were, in the colour chosen. Set aside: a colour picker; a stronger dimming of the tiles; a colour following the tiles' luminance. |
| 2026-12-06 | Transmission, on the owner's word after one objection ([`outputs-and-transmit.md`](outputs-and-transmit.md), Part 2): the rule of 2026-11-08 no longer keeps transmission out of the code, and keeps its effect: Radiolack never transmits until the owner, licensed, decides otherwise in a row of its own. The transmit functions that an amateur licence allows and a plugin could offer, APRS's first (the frames of KISS programs, a position beacon, acknowledgements, messages, digipeating), are built now, the owner's choice over writing them at the enabling, knowing that the device's part stays unexercised until then, and shown in the interface greyed, with a note that says why; the same for every future plugin. One gate, `radiolack.transmit.ENABLED`, the literal False, which no setting, file, option or client changes, only a reviewed commit and a release, checked first at the one function through which anything asks to transmit, where a KISS program's frames are refused and counted, and again at the one point where samples would reach a device; no test sets it True, and nothing opens a transmit stream, the stand-in SoapySDR module's included. The frames, the modulator and channel access are tested on synthetic samples that Radiolack's own decoders read back. The call sign, the bands and the power are settings of this computer, empty, none and lowest by default. Enabling takes the owner's licence and call sign, this decision row, a review of AGENTS.md's rule and tests on a dummy load. A transmission that no amateur licence allows (ADS-B, Mode S, AIS, the ISM sensors', a replay of signals received outside the amateur service) is never built nor shown. The five APRS functions are built now, the owner's yes to the list; POCSAG's amateur paging and the satellites' uplinks come with their plugins; the VFO's voice and CW, FT8 and WSPR are not planned. Set aside: the gate, the greyed interface and the refusal alone until the enabling; the frames' builders alone. |
| 2026-12-06 | The legal notice brought up to date, on the owner's word, who asked that the texts protecting them be checked: it now says that Radiolack does not transmit, that any transmit function it shows is greyed and disabled, and what the user alone answers for should a later version enable one (the licence, the frequencies, power and modes it allows, identification, the transmitter's harmonics and spurious emissions, interference); this replaces, while transmission stays disabled, the decision of 2026-11-16 not to say that Radiolack only receives, and the notice is read again at the enabling. It also names what the plugins decode and the maps among what may be wrong, the plugins' results and journals among other people's data, the user's responsibility for passing them on to other programs or to networks that publish them, the online map backgrounds' tile servers among the connections, which learn this computer's address and the places shown, and OpenStreetMap among the third parties; and the band plans as a guide written from regional and national documents, no longer "simplified" (2026-11-16). Checked against what Radiolack does, not by a lawyer. |
| 2026-12-06 | The plugins' local outputs ([`plugins.md`](plugins.md), Local outputs; [`outputs-and-transmit.md`](outputs-and-transmit.md), Part 1), on the owner's word, for ADS-B first and APRS's KISS next: a plugin serves its frames in a standard format on 127.0.0.1 alone, to this computer's programs such as a site's feeder, which the user installs and runs; Radiolack reaches no site and keeps no account. ADS-B's Beast on port 30005, with a signal level and a 12 MHz count of the decoder's samples that serves no MLAT, and AVR on port 30002; each off by default, saved with the radio, set from this computer alone, in the plugin's settings or by `--output`; a client that does not keep up closed, a taken port leaving the plugin decoding, what each client sends taken by a connection of its own, discarding by default. SBS on port 30003 follows in a pull request of its own, readsb writing it from Beast meanwhile. Set aside: sending to the sites from Radiolack; MLAT. |
| 2026-12-06 | ADS-B's SBS output, BaseStation's lines on port 30003, on the owner's word, on the local outputs' core as the decision above planned: a line per message that the decoder reads, as readsb writes them, `MSG,1` the call sign, `MSG,3` the altitude and position, `MSG,4` the velocity over the ground and the vertical rate, `MSG,8` the all-call reply, in UTC, off by default like the others. readsb reading Beast from Radiolack stays an alternative. Set aside: surface positions and squawks, which the decoder does not read. |
| 2026-12-06 | The other receivers' plugins in the pane ([`plugins.md`](plugins.md), Where the other receivers' tabs stand), on the owner's word, who runs ADS-B and APRS on two receivers and reached the second through Decode alone: after the tabs of the receiver shown, a tab per plugin that runs on another receiver, its receiver's number and no count, whose press shows that receiver and the plugin's tab, as Show does. Set aside: following every receiver's results on every interface, which would send each plugin's results to every client. |
| 2026-12-07 | The top of the spectrum, as the owner chose from clickable mock-ups: the bookmarks' names, which stood on a line at 70 px and touched the S-meter, now stand along the bottom of the spectrum, each with a line of 7 px down to the frequency scale, below the noise floor where the trace says little, and clear of the readout whatever it shows; a name that would cover the one on its left, or the button that shows the whole span, is left out, as before. The readout stands on a backdrop, the silhouette: under each of its lines, the frequency, the line under it, its buttons whole, and the S-meter, a rounded shape 14 px wider and 4 px taller on each side, the shapes dark (#040608 at 0.715, 0.65 raised by a tenth on the owner's word) and blurred together by 8 px into one soft silhouette, over the spectrum blurred by 8 px within the same shapes, whose edges fade in over 32 px. It follows the readout's lines as they change, measured only when the readout, its frequency or its line under the frequency changes or the window does. The interface alone changes ([`veil.js`](../../src/radiolack/web/veil.js)); the mock-up's line of names at the top no longer holds. Its cost in the window, where WebKitGTK paints on the processor and blurs again at each frame of the spectrum, measured on the owner's laptop the same day (Intel HD 620, WebKitGTK 2.54.3, GNOME on Wayland, an RSPdx-R2 through SoapySDR; 0.35.0 against this change, each opened twice in turn, 45 s each): WebKit's page process takes 12.5 points of a core more (45 to 57.5), the main process 8.7 fewer (26.8 to 18.1) and GNOME Shell 3.2 fewer (14.4 to 11.2), 0.5 more in all; the graphics card's 3D time moves the same way (page +6.3, main -2.4, Shell -4.0) and stays the same in all, and memory does not change. The work moves into the page's process rather than grows, on a modest computer: the backdrop stays as it is. Set aside: the names under the readout, beside it, with leaders to their frequency, or folded into pins; a halo, a card, frosted glass, a band across the top, a shadow around the letters alone and a backdrop that darkens with the trace behind it; the silhouette's tighter, ampler, welded, tiered and frosted variants. |
| 2026-12-07 | The volume and the waterfall's handle under a mouse, on the owner's word: the speaker's gauge, which showed only while the volume changed and let no pointer through, shows as soon as the mouse is over the speaker and stays while it is over the speaker or the gauge, a bridge of 9 px covering the room between them, then leaves 0.4 s after the pointer did; while it shows, a press on its track sets the volume there, a drag along it follows the pointer and the wheel over it steps the volume, as over the speaker. While the decoders' pane is folded, its handle under the speaker, which the gauge covered, the gauge opens under it instead, on the owner's word, the pointer leaving the speaker for 0.4 s as it crosses the handle. The waterfall's handle keeps the time shown written while the mouse is over it, and leaves it 0.4 s after. A finger, which hovers nothing, keeps the gestures as they were. Set aside: a gauge beside the handle, between 10 s and 20 min, the owner keeping the text alone; a delay before the gauge shows, which would make it slower. |
| 2026-12-07 | The maps' settings ([`map-settings.md`](map-settings.md)), designed with the owner one question at a time on a mock-up: a Map settings button under the map's buttons opens the map's settings in the map, a card on the computer and a sheet on one view, this plugin's map first, then every map's; Decode loses its Map part and the rings, and keeps the units. Shared by every map and set from this computer alone, as before: the antenna's position, the custom tile server and the tile file. Each plugin's, kept by the engine and set from this computer alone: the background. Each plugin's and each interface's own: the range rings, their colour, and three new settings, the tiles' dimming, the labels and the tracks' length. A satellite background, EOX's Sentinel-2 cloudless of 2016, CC BY 4.0, without a key, the one source whose terms, read that day, allow it. The buttons smaller, 28 px with a mouse and 36 px drawn and 44 px to a finger, + and − joined, and smoother: the zoom, the recentring and the arrow keys glide, a finger's flick carries on, none of it under reduce motion. Set aside: every setting kept by the engine and shared, or every setting each interface's, the background included; EOX's later years (non-commercial), the IGN's photographs (the layer's licence unconfirmed), Esri, Google, Bing, Mapbox and MapTiler (an account or a key), each still possible as a custom server; the settings in the plugin's settings card; Decode keeping the shared part; a heading-up map; the map's own distance unit; the reception's coverage. |
| 2026-12-07 | The pane's tabs as a browser's ([`plugins.md`](plugins.md), Where the tabs' order stands), on the owner's word: the tabs keep the order they opened in, whichever receiver is shown, where the receiver shown's came first and a press on another receiver's tab moved it to the front; Stop stops the plugin shown alone and shows the next tab, on its receiver, where the pane went with the receiver shown's last plugin though another ran on; no "stop all". |
| 2026-12-06 | DRM, on the owner's word: no DRM code, pull request or change to its design until the owner has discussed the spike's findings; until then a DRM session decodes and reports only. |
| 2026-12-08 | The waterfall across receivers, on the owner's word ([`plugins.md`](plugins.md), Where the tabs' order stands): a tab of a plugin on another receiver shows that receiver, whose waterfall starts again, while every plugin keeps decoding on its own receiver; kept so, as keeping each receiver's waterfall would send every receiver's spectrum frames to every interface, remote ones included. |
| 2026-12-08 | The crash of WebKitGTK 2.54.3's page process with the Orca screen reader on, as the focus reaches ADS-B's map ([`plugins.md`](plugins.md), Limits), left for later on the owner's word, for a session of its own. |
| 2026-12-08 | Several sessions at once, on the owner's word (AGENTS.md, Several sessions at once): one orchestrator session alone tags releases, keeps the milestones' state, keeps git coherent and parallel sessions off each other's files, and forwards the acceptance tests; every other session merges its own pull request once its checks are green. Set aside: the orchestrator merging every pull request, which made it a bottleneck before. |
| 2026-12-08 | Acceptance tests after their release, on the owner's word (AGENTS.md, Several sessions at once): a merged pull request's tests are listed at once, so that none is lost, and reach the acceptance plan only once their version is released, published and installed on the owner's laptop, so that each test runs on the components it checks. |
| 2026-12-08 | Release 0.37.1 in place of 0.37.0: the tag `v0.37.0` was pushed on 2026-12-07 during an outage of GitHub Actions, which lost its push, so that no release ran; as a published tag never moves, the same content was tagged again as 0.37.1, on the owner's yes. `v0.37.0` stays a tag without a release (AGENTS.md, Commands, Release). |
| 2026-12-08 | The satellites, the third plugin, designed with the owner one question at a time ([`plugins.md`](plugins.md), Satellites, the third plugin), from the owner's wish to listen to the ISS: one plugin for every satellite, the ISS first, rather than one for the ISS, which brings no decoder of its own, and brought forward from the scheduling's step, which stays with Meteor-M. It predicts the passes over the antenna from orbital elements, a file imported or CelesTrak's as the option of this computer designed on 2026-12-03, through `python3-sgp4`, which the package recommends (in Debian 12 and 13 and Ubuntu 24.04 and 26.04), and announces a pass five minutes before it rises above a minimum elevation, 5° by default. Follow moves the VFO with a satellite's Doppler, the readout keeping the nominal frequency with a chip that gives the Doppler and the offset that the wheel adds, APRS's channel following too; the VFO never moves without the user's press. Its satellites come from a file that ships, `web/satellites.json`, and from the user's own, saved as bookmarks are. Its views: a timeline of the passes and a sky plot, chosen on clickable mock-ups, the table and the map. Its uplinks are built behind the gate and greyed, APRS's alone, through `transmit.request`, which refuses them, without personal defaults: the voice uplink waits for the VFO's voice transmission. On the owner's word the same day, SSTV is a plugin of its own, right after this step, and the VFO's voice transmission follows it, a design step that amends [`outputs-and-transmit.md`](outputs-and-transmit.md), behind `transmit.ENABLED` and greyed, which serves the satellites' FM repeaters, the repeaters on the ground and shortwave. Set aside: a plugin for the ISS; scheduling and Follow by itself now (with Meteor-M); the table and the map alone; the received frequency in the readout; the shipped satellites alone; a port of SGP4; the voice uplink now; a rotator's control, the satellites' telemetry and Ham TV, later. |
| 2026-12-08 | SSTV, the fourth plugin, designed with the owner one question at a time ([`plugins.md`](plugins.md), SSTV, the fourth plugin), right after the satellites as their design decided: it decodes the VFO's audio, in SSB on shortwave and in NFM for the ISS and on 2 m, and brings the images, the kind of result that no plugin gave yet, and the gallery that Meteor-M takes up. Every known mode, the owner's choice over the common ones: Robot, Martin, Scottie, PD, Wraase SC2, Pasokon, MMSSTV's narrow modes and the black-and-white ones. The mode from the VIS code, else from the sync pulses' period, or imposed by a setting; the slant and, in SSB, the tuning's error corrected from the sync pulses; an image cut short kept, marked incomplete; the FSK ID read. The gallery keeps the latest 50 images in memory, each with Save, into the recordings folder as a PNG, and Download, to the device that looks at it; a setting, Save every image, off by default and saved with the radio, writes each image as it ends. Its tab, layout A on a clickable mock-up: the image being received large, an info line and a tuning indicator under it, the gallery a strip at its foot, a grid at the right in the whole window, the same stack on the iPhone. Suggested on the four plans' image modes centres and during Follow of a satellite's SSTV downlink. Sending an image is built behind `transmit.ENABLED` and greyed, its encoder now, read back by the decoder and refused by `transmit.request`, its way to a transmitter with the VFO's voice transmission ([`outputs-and-transmit.md`](outputs-and-transmit.md), Inventory). A spike first, its rules set before the measure: 5% of a core at most, 95% of each family's images found at 10 dB, nothing started over an hour of noise, the slant and a 100 Hz tuning error corrected. Set aside: the common modes or the ISS's alone; every image written, or Save alone; the inventory's line alone, or no transmission shown; the band plan's suggestion alone; the audio kept to decode an image again; the VIS alone; Live \| Gallery and the gallery's grid first. |
| 2026-12-09 | The satellites' data and predictions ([`plugins.md`](plugins.md), Where the satellites' data stands), decided with the owner one question at a time before their pull request 3: the engine and the protocol alone, the interface waiting for pull requests 4 and 5; the shipped file holds the ISS and the FM satellites that AMSAT reported heard in the week before, with their sources in [`band-plan.md`](band-plan.md), The satellites' file; the orbital elements are imported from a file by its full path, typed on this computer, as the map's tile file is; CelesTrak's option is kept and reported, its client written and tested against a stand-in, and nothing fetches before the plugin, pull request 4. Set aside: an interface for the user's satellites and the import now; the ISS alone, or every FM satellite listed; a file sent from the browser; fetching from CelesTrak at once. |
| 2026-12-09 | The satellites' plugin ([`plugins.md`](plugins.md), Where the satellites' plugin stands), decided with the owner one question at a time: its pull request 4 split into 4a, the engine (the core's input without samples, the entities, the notice, Follow and APRS's channel following it, the protocol, `--decode satellites`, CelesTrak's fetches, the fake rtl_tcp's device and `tools/watch_plugin.py`), and 4b, the interface (the table with Follow, Follow's chip, the notice in the status line and the plugin's settings). During Follow, tuning the VFO another way, a typed frequency, a bookmark, the band plan or an older interface's tuning, ends Follow; the wheel and a drag, which the interface sends as an offset, keep it, and so do the mode and the filter. Set aside: one pull request for both; any tuning becoming the offset. |
| 2026-12-09 | The satellites' interface, pull request 4b ([`plugins.md`](plugins.md), Where the satellites' plugin stands), decided with the owner one question at a time: everything in 4b, the user's satellites' editor included; the arrow keys, like the wheel, add an offset during Follow, by the fixed tuning step, or with Automatic 100 Hz in NFM and 10 Hz otherwise; the antenna's position also in the satellites' settings, the maps' own fields, since their tab has no map before pull request 5; the interface's workflow installs the `satellites` extra so that the browser tests follow the fake satellite. Set aside: the editor in a pull request of its own; the arrows ending Follow; the position typed in a map's settings alone. |
| 2026-12-09 | The satellites' views, pull request 5 ([`plugins.md`](plugins.md), Where the satellites' views stand), decided with the owner: on the satellites' map, the selected satellite's ground track for one orbit is always drawn, and Map settings' Tracks keeps its meaning, the way each satellite came, the plugin's length, a quarter or none. Set aside: Tracks choosing the ground track; the ground track alone, without the satellites' tracks. |
| 2026-12-09 | DRM after its spike, decided with the owner one question at a time ([`later-milestones.md`](later-milestones.md), section 6), which lifts the rule of 2026-12-06 for this milestone: all of DRM below 30 MHz, the robustness modes A to D, the occupancies from 4.5 to 20 kHz, every protection, hierarchical modulation, several services, then the data services and the slideshow, built first as the spike checked them on real broadcasts, robustness mode B at 10 kHz, and then a case per pull request on the test modulator's signals; the best reception from the first decoder, a channel estimate in time and frequency and decoding iterations set by measure; the Viterbi decoder alone compiled, a C library loaded through `ctypes` from the second package; a mode of the VFO, not a plugin; and the seven lessons of the owner's recordings in the design. |
| 2026-12-10 | DRM is published, on the owner's word after a read-only audit of its licences, which found no copy of Dream, faad2, FFmpeg or ETSI's prose: README.md notes the patent pools of AAC, HE-AAC, xHE-AAC and DRM30 and that Radiolack holds no AAC code, using the system's `libfaad2` and FFmpeg; `packaging/copyright` names the source and faad2's notice. Set aside: building DRM without publishing it until a legal opinion. |
| 2026-12-10 | DRM's mode in the interface, its pull request 5 ([`later-milestones.md`](later-milestones.md), section 6), as the owner chose: a chip beside the mode, whose details a pointer over it or a press on it shows, the station's label in the band's place under the frequency and its text message at the head of the status line; and the audio in mono for now, a stereo station's two channels averaged, stereo left for later. |
| 2026-12-10 | DRM's robustness mode A, its pull request 6a ([`later-milestones.md`](later-milestones.md), section 6), is checked on the test transmitter's signals alone, as the owner chose: no broadcast received here uses it, Dream is not built here, and README.md says that mode A was never received on the air. |
| 2026-12-10 | DRM's other spectrum occupancies, 4.5 to 20 kHz, its pull request 6c ([`later-milestones.md`](later-milestones.md), section 6), as the owner chose: the VFO's filter follows the signal by itself, searching on 10 kHz around the VFO, then passing the width that the station announces, which the spectrum shows; no width to set, and the neighbours stay out while the station is narrow. Checked on the test transmitter's signals alone. |
| 2026-12-10 | DRM's hierarchical modulation, its pull request 6d ([`later-milestones.md`](later-milestones.md), section 6), dropped by the owner: ES 201 980 has reserved the FAC's MSC modes that named it since its version 4 and no station sends them, so the receiver refuses them by name, as a reserved code, and the milestone goes on to several services. |
| 2026-12-10 | DRM's several services, its pull request 6e ([`later-milestones.md`](later-milestones.md), section 6), as the owner chose: the chip's details list a station's audio services by name, where a press plays one on every interface, the first by default; the choice is never saved and goes as the VFO moves. |
| 2026-12-10 | SSTV's spike ([`plugins.md`](plugins.md), SSTV's spike's result), decided with the owner after the measure: rule 4's colours' mean error read as the colours' cast, each colour's mean error, which a tuning wrongly corrected moves, as the mean absolute error of Robot's and PD's images at 20 dB, 5.0 to 6.8%, is the noise's and not the corrections'; so read, the four rules pass and the decoder stays Python. Set aside: 7% for Robot and PD; rule 4 at 30 dB; smoothing the colours in the decoder. |
| 2026-12-10 | Follow's downlink ([`plugins.md`](plugins.md), Follow's downlink), decided with the owner one question at a time after a pass where Follow on the ISS took 437 MHz, the downlink nearest a VFO left near 435 MHz: a list in the satellites' table's Downlink cell, each downlink named by its use, on a line of its own under the satellite's on one view; voice first by default, then the repeater, APRS, SSTV, a beacon and telemetry, the engine's default alike; the choice kept per satellite with each interface's preferences; another chosen during Follow followed at once, the offset back to zero. The protocol is unchanged. Set aside: a menu beside Follow; a Follow per downlink; the downlink nearest the VFO or the file's first as the default; a choice shared by every interface; the list held still during Follow. |
| 2026-12-10 | ADS-B's surface positions ([`plugins.md`](plugins.md), Where ADS-B's surface positions stand), decided with the owner one question at a time after asking whether ADS-B hid aircraft on the ground: type codes 5 to 8 decoded, a landing aircraft kept on the map frame after frame, one first heard on the ground placed near the antenna's position or else near any aircraft placed, without either in the table alone; an On ground column, the altitude and vertical rate cleared on the ground, the map's label reading "ground" and the aircraft drawn fainter; the speed and track over the ground; the surface vehicles kept; SBS's `MSG,2` written. Set aside: the antenna as the only reference; the altitude cell written "ground". |
| 2026-12-10 | Faster changes, on the owner's word after asking why each change took so long (AGENTS.md, Several sessions at once): before pushing, a session runs the tests of what it changed, the type check and the touched area's browser tests on one browser, and leaves the whole suite to CI, which runs it on both Pythons and the three browsers before any merge; on this repository, which the owner owns, it pushes and opens its pull request without asking, still stopping for a design question, a release, sudo or the owner's key. Kept: CI's checks before the merge and main's runs read after it. Set aside: merging without CI's checks. |
| 2026-12-11 | DRM's data ([`later-milestones.md`](later-milestones.md), section 6, pull request 7), decided with the owner one question at a time: Journaline and the slideshow decoded, a pull request each, Journaline first; the Broadcast Website named, never shown, a broadcaster's HTML in the window being a risk; what shows in a "DRM" tab of the plugins' pane, beside the spectrum or on its own view on a phone, opened from the chip's details or the tab, never by itself, appearing as the first pages come; ETSI's standards downloaded on the owner's yes and kept out of the repository. Set aside: the slideshow alone; the website shown as text or in a sandboxed frame; everything in the chip's card; a tab that opens by itself. |
| 2026-12-11 | DRM's slideshow ([`later-milestones.md`](later-milestones.md), section 6, pull request 7b), decided with the owner one question at a time: shown in the DRM tab beside Journaline's pages, Pages and Slideshow at its head when the station sends both, the tab appearing and never opening by itself; the latest image alone, in memory until the VFO moves, saved to the Downloads folder only by its Save button. Set aside: a thumbnail in the chip's details; a history of images; saving every image by itself. |
| 2026-12-11 | SSTV's other modes, its pull request 3 ([`plugins.md`](plugins.md), SSTV's other modes), decided with the owner one question at a time: the modes whose published timing is incomplete (Robot 12 and 24, Wraase SC-2 30, 60 and 120, the black-and-white 8, 24 and 36) are built, their gaps deduced and marked so, the slant still fitted to the pulses; the FSK ID is read in MMSSTV's format, which no standard fixes, from the descriptions in prose of its author and other programs, no other program's code, its bits in either order. MMSSTV's narrow modes (MP-N and MC-N), whose tones no source gives whole, are left out. Set aside: leaving the incomplete modes out until a complete source appears; no FSK ID until a specification is published. |
| 2026-12-13 | The VFO's voice transmission, designed with the owner one question at a time ([`outputs-and-transmit.md`](outputs-and-transmit.md), Part 3), right after SSTV as the decision of 2026-12-08 placed it, behind `transmit.ENABLED` and greyed: everything built now, the microphone's path included, the owner's choice over writing that path at the enabling, the page never asking for the microphone while the gate is shut; the voice from the microphone of the page that presses TX, this computer's window, a remote browser or the iPhone; FM, USB, LSB and AM, the owner adding AM; on a repeater's output that the band plan names, the shift to its input automatic, None or typed, a CTCSS tone and a 1750 Hz burst; push to talk held by default or pressed to start and stop, a longest transmission of 3 minutes by default, the engine ending any transmission that no audio reaches for half a second; paired devices transmitting only when this computer's switch allows it, off by default; a fixed audio chain with Mic level and a meter, and an Advanced section, the owner's request, with compression, bass and treble, FM's deviation and VOX, off; TX beside the mode chip with a Voice card behind its arrow, the station's settings in Settings' Transmit part; identification complete and the user's choice, the owner's request: a reminder, on, an automatic identification in CW or in the user's recorded voice, off, and a log of every transmission, the voice's, APRS's and SSTV's, on, never the voice itself; the shown receiver's device by default, half-duplex, or another receiver's through Transmit through, so that a satellite's downlink is heard during its uplink, Follow giving the uplink, its Doppler and its tone. Shared modulators serve SSTV's Send an image, the satellites' voice uplinks and APRS's FM. Set aside: the microphone written at the enabling; a sound file or the computer's sound card as the source; FM and SSB alone; the shift by hand alone or kept in bookmarks; a fixed longest transmission; this computer alone, or every paired device, transmitting; the fixed chain alone; a Voice tab in the plugins' pane, or everything in Settings; a logbook of contacts with ADIF's export, a design of its own; the shown receiver's device always. |
| 2026-12-14 | The ISM sensors' plugin, designed with the owner one question at a time ([`plugins.md`](plugins.md), ISM sensors, the fifth plugin), received only: its protocols written from public documents where one exists and otherwise ported from rtl_433 file by file under its GPL-2.0-or-later, compatible with GPL-3.0-or-later: the owner keeps the decision of 2026-12-03, over a brief that forbade any copy and over public documents alone, so rtl_433 is ported, never run, each ported module naming rtl_433's version and commit and keeping its notice, which `packaging/copyright` repeats, its tests against a modulator written apart, never against data taken from rtl_433; known frequencies with its decoder at 433.92 and 868.3 MHz in Europe's and France's plans and at 315 and 915 MHz in the Americas', 315 MHz after reading 47 CFR 15.231; weather stations, probes, tyres, meters and remote controls in this milestone, the owner's choice over the weather and remotes first; one chain of pulses, OOK and FSK, for every protocol; every protocol tried, each with a box, a frame without a check kept only when it repeats; its own channel, 250 kHz or 1 MHz, or the receiver reserved from Start…; a decoder that the user describes without code, its positions on the map, the owner's answer to a tab of one's own with scripts, LoRa, scripting and AI agents going on the roadmap, each designed apart; Sensors | Journal, grouped by family, the map only for an entity with a position; the saved journal and a local output in JSON lines, the time inside the object; names that follow a probe's new identifier through its channel; tyres and meters unticked by default, an encrypted meter's content never decrypted, no key taken; a spike first with the stricter rules, 95% at 10 dB and two sensors at once; ten pull requests, the weather first. No ISM transmission is built or shown. Set aside: rtl_433 alone; scripts in this milestone; a tab per family; MQTT; everything ticked. |
| 2026-12-14 | ISM's spike ([`plugins.md`](plugins.md), ISM's spike's result), decided by the owner after the measure: rules 2 and 3 pass, 100% of every coding at 10 dB, 97.5% of the pairs and no frame that was not sent over an hour of noise; rule 1 fails after its two reworks, 15.6% and 28.8% of one core under the owner's other work, about 12.4% and 22.8% on an idle computer, the core's channel filter 39% and 27% of it; the chain stays Python, its cost accepted as measured. Set aside: a compiled part, as DRM's; fewer protocols, which save little; a second measure on an idle computer. |
| 2026-12-14 | No known frequency at 315 MHz for the ISM sensors, decided by the owner after reading ([`plugins.md`](plugins.md), Where ISM stands): 47 CFR 15.231 gives ranges and names neither 315 nor 433.92 MHz, and Report ITU-R SM.2153-10 (06/2026) names 312 to 316 MHz in Region 3 (China, Japan, some APT countries) and the UAE alone, none in Region 2; the frequency is typed. Set aside: 315 MHz in Asia-Pacific's plan, where it would become ISM's default, which Australia's and New Zealand's 433.92 MHz contradict. |
| 2026-12-15 | The AIS plugin, designed with the owner one question at a time ([`plugins.md`](plugins.md), AIS, the sixth plugin), received only: one channel of the span about 100 kHz wide centred between AIS 1 and AIS 2, both decoded at once, or the receiver reserved from Start…, the VFO's audio left out; the messages that carry an identity or a position read field by field (1 to 5, 9, 11, 18, 19, 21, 24, 27), the broadcast safety texts (14), and the meteorological and hydrological message (8, DAC 1, FI 31) on the map, the owner's choice over identities and positions alone; sources mixed for the most complete decoder, the owner's words: ITU-R M.1371-5, IMO SN.1/Circ.289 and gpsd's description of AIVDM where they suffice, AIS-catcher, GPL-3.0-or-later, ported file by file for its more sensitive demodulation and every other binary message that it reads, its notice kept and repeated in `packaging/copyright`, the test modulator written apart; an FM discriminator at several sampling phases and a coherent demodulation both measured at the spike, the coherent one kept if it gains 1 dB within 10% of a core, no bit corrected; Vessels \| Journal beside the map, the table grouped by family, an entity per MMSI gone after 30 minutes, tracks an hour long, names that the user gives; silhouettes of Radiolack's own by type, turned to the heading and coloured by type, the owner's choice over one colour, each colour checked against every background; the saved journal in `!AIVDM` sentences led by NMEA 4.10 tag blocks, a local output NMEA on port 10110 and a second, JSON, on port 8435, the owner's choice over NMEA alone; `decoder: "ais"` on AIS 1 and AIS 2, Frequency the midpoint of the two, typed where an authority moves them; a spike first, 95% of messages at 12 dB of C/N in 25 kHz, under 10% of a core, nothing not sent over an hour of noise; eight pull requests. No AIS transmission is built or shown, the addressed messages' content (6, 12) is never shown, and Radiolack feeds no online service. Set aside: the channel alone; the VFO's audio; documents alone; one colour; a JSON journal; following message 22. |
| 2026-12-15 | AIS's spike ([`plugins.md`](plugins.md), AIS's spike's result): the three rules pass on the owner's laptop, 9.0% of one core with both demodulations, the core's channel filter included, 100% of the messages at 12 dB on each channel and 97.5% at 6 dB, nothing that was not sent over the measure and an hour of noise; the rule set with the owner beforehand keeps the coherent demodulation, which gains 5.9 dB at least, with the discriminator beside it. The link and messages are read from ITU-R M.1371-6 (02/2026), the edition in force, which replaced M.1371-5 after the design was written. |
| 2026-12-17 | AIS done, its eight pull requests merged (#286 to #300, [`plugins.md`](plugins.md), AIS's pull requests), with the owner's choices made along them since 2026-12-15: every broadcast application of message 8 read, the IMO circular's, Inland AIS's (DAC 200, CESNI's ES-RIS) and the regional ones of IALA's collection, their area notices and routes drawn on the map as lines and areas; the dangerous cargo (FI 25) shown as AIS-catcher's raw codes; inland gauges, bridges and signal stations without a position rows of the table without a point on the map; a name that the user gives a vessel shown in place of the one it sends, which stays on its card as "Broadcast name"; Radiolack used anywhere in the world, no choice narrowed to the owner's region (AGENTS.md, Conventions); and the receiver reserved for AIS centred 256 kHz above its channel, 162.256 MHz at 1.024 MS/s, rather than on it as designed, as a receiver's IQ image put each AIS channel on the other, a strong ship masking the weak ones there ([`plugins.md`](plugins.md), What AIS is, Reserved). The ISM sensors' reservation, centred on its channel, may meet the same image: not measured yet. |
| 2026-12-17 | The pagers' plugin, designed with the owner one question at a time ([`plugins.md`](plugins.md), Pagers, the seventh plugin), the first of private correspondence: named Pagers (`pagers`), POCSAG in its pull requests and FLEX after them in the same plugin, designed apart, multimon-ng's `demod_flex.c` (GPL-3.0-or-later) portable as FLEX's specification is not public; the content shown in the clear with the private family's defaults of 2026-12-03 and nothing more (started from Decode or `--decode` alone, never suggested nor by itself, in memory unless saved, never on the network, in the log or a problem report, the line on the law, nothing decrypted); numeric, alphanumeric and tone-only pages at 512, 1200 and 2400 bauds at once, both polarities, and a setting Read messages as, Automatic by default; a setting Listen, "The VFO" by default, a flat channel that follows the VFO's frequency and the plugin's own FM discriminator, never the VFO's audio, whose de-emphasis and 280 Hz high-pass spoil POCSAG's NRZ, or "Its channel" at Frequency, and the receiver reserved from Start…; the band plan's entries only where primary documents name them, the amateur paging frequency 439.9875 MHz and each region's paging bands, `decoder: "pagers"`; Messages \| Addresses without a map, an entity per address gone after an hour, names that the user gives, and a setting Only these addresses that drops the others' pages as they are decoded; the saved journal in multimon-ng's lines, local outputs multimon-ng on port 8437 and JSON on port 8436, off by default; Send a page built behind `transmit.ENABLED` and greyed, its encoder and modulator read back by the plugin's decoder, never a DAPNET transmitter; a spike first, under 10% of a core, 95% of pages at 12 dB of C/N in 12.5 kHz at each rate, nothing not sent over an hour of noise, the bits corrected a codeword chosen by that rule; eight pull requests. Set aside: the content hidden by default; the addresses alone; one rate; a plugin for POCSAG alone; the VFO's audio; no band plan entry; the views without the filter; the journal without outputs; a DAPNET transmitter greyed. |
| 2026-12-17 | The pagers' spike ([`plugins.md`](plugins.md), Pagers' spike's result): the three rules pass on the owner's laptop, 6.3% of one core, the core's channel filter included, 100% of the pages at 12 dB at each rate, nothing that was not sent over the measure and an hour of noise. The third rule keeps two bits corrected a codeword; the owner chose one, for a margin on the air (a codeword received four bits wrong never taken for another, a random word passing one time in 62 rather than about one in four), at the cost of 84% rather than 99% of the pages at 2400 bauds at 6 dB. A transmission at 2400 bauds could open one at 1200 bauds without its preamble: a codeword found alone now opens none while another rate follows one. Set aside: two bits, which the rule kept. |
| 2026-12-18 | The interface's look and its UI and UX rules, decided with the owner one question at a time from 2026-12-17, after an audit against the owner's own conventions for every project and on mock-ups kept outside the repository (AGENTS.md, Conventions). The look is a night studio, the interface's chrome a warm graphite console around its screens, redesigned on the same layout, its controls, gestures and places unchanged. The chrome is warm graphite (#1f1d1c, #272423) with warm text (#eeebe6, and #b3ada5 for the lesser words, lighter than the mock-up's #ada69e to keep 4.5:1 on a tag's tone) and one accent, cream (#efe7d4). Panels are set apart by their tone, without outlines, and a little denser. Buttons are raised, with a fine outline and a soft shadow, the primary one cream with a soft glow; tags are tonal. The screens keep their palette: the spectrum, the waterfall and its palettes, chosen in Display, the VFO's blue and the readout's blurred veil. The fonts are local alone: Nimbus Sans, then Liberation Sans, Helvetica and Arial, the frequency's digits light. The S-meter is a row of round dots, green, amber then red with the level, those not reached faint in their colour; the squelch's threshold is the dot ringed in cream, and while the squelch is closed the dots reached are half lit. Transmission's lamp, once Radiolack transmits, is a red dot with the letters TX at the frequency's left, fading in and out, lit by the engine's transmit state alone ([`outputs-and-transmit.md`](outputs-and-transmit.md), Part 3). The rules: every text at 4.5:1 at least against its background, large text and a component that its outline alone shows at 3:1, computed; no character drawn as an icon, the close and back buttons the interface's SVG icons; the canvases' colours and font from one module, `web/palette.js`, which repeats style.css's tokens, a test checking that they agree; a note two short sentences at most, saying what would surprise, the rest in README.md, its new words shown to the owner before they land. Already met: no emoji, no font from the network, no assistant's voice. Set aside: the mockup's style kept as it was, and about sixty other directions and variants; an ON AIR tally; a seven-segment frequency; the meter's other closed states (grey, colours intact with an amber ring, hollow dots, the word SQL); nine other buttons; four other lamps; notes folded behind a More; the canvases' colours left where they are. |
| 2026-12-18 | FLEX in Pagers, designed with the owner one question at a time ([`plugins.md`](plugins.md), FLEX in Pagers): built without a FLEX signal known to be in reach, the owner's choice, its test transmitter carrying the validation and the acceptance perhaps the interface alone; multimon-ng's `demod_flex.c` ported at its commit 1885e75 (GPL-3.0-or-later), the test transmitter written apart from public descriptions; the four modes, 1600/2, 3200/2, 3200/4 and 6400/4, every phase, by each frame's synchronisation, on Pagers' channel with POCSAG at once; the same tab with a field Protocol and FLEX's mode, split messages shown whole, a group message once with its capcodes, binary messages in hexadecimal, Only these addresses for both; multimon-ng's FLEX lines in the journal and the multimon-ng output, `"protocol": "FLEX"` in JSON, no new port; nothing sent in FLEX; five pull requests, a spike first, under 10% of a core with POCSAG, 95% of the messages at 12 dB of C/N in 12.5 kHz in 2-FSK and 18 dB in 4-FSK, nothing not sent over an hour of noise. Set aside: public sources alone; GNU Radio's decoder; 2-FSK or 1600 bit/s alone; a view per protocol; FLEX in JSON alone; FLEX's own ports; FLEX sent greyed; 12 dB for every mode. |
| 2026-12-18 | FLEX's spike ([`plugins.md`](plugins.md), FLEX's spike's result): the three rules pass on the owner's laptop, 8.5% of one core for POCSAG and FLEX together, the core's channel filter included, 100% of the messages at 12 dB in 2-FSK and 18 dB in 4-FSK, nothing that was not sent over the measure and an hour of noise with a bit corrected a codeword, as POCSAG's, two bits returning four. The test transmitter written apart from public documents, the rate words alone the port's. |
| 2026-12-19 | Meteor-M, the eighth plugin, and the scheduling, designed with the owner one question at a time ([`plugins.md`](plugins.md), Meteor-M, the eighth plugin, and Scheduling), the last step of the plugins' list: Meteor-M N2-3 and N2-4's LRPT on 137.900 and 137.100 MHz, at 72k and 80k, which readies N2-5 (announced for 2027 at the earliest); each channel in grey and one composite chosen by itself, natural colour by day and inverted infrared by night; the image north up with the offline map's coastlines and borders drawn over it, a setting hides them, and laid on the plugin's map, a raster layer that the map gains; the satellite's channel recorded during the pass, about 0.8 GB, decoded after the set and deleted unless Keep the pass's I/Q, off by default, and any SigMF recording that covers its frequencies decoded, the core's recording input; a plugin of its own, `meteor`, its tab layout A on clickable mock-ups (SSTV's: the image large with its views, Image \| Map, the passes' gallery), Save every pass on by default, 20 passes in memory; written from CCSDS's recommendations, the operator's description of LRPT and JPEG's standard, its demodulator ported from meteor_demod (MIT, commit bf8f6eb), SatDump set aside as GPL-3.0 only unless the spike finds meteor_demod short; a spike first, its rules set before the measure: recording under 5% of a core and a 12-minute pass decoded within 12 minutes of one core, 95% of the lines at 4 dB of C/N in 150 kHz, nothing over an hour of noise. The scheduling is the engine's, running without any interface or plugin: an Auto box per satellite, on a receiver, above a minimum elevation, 20° by default, a pass skipped or added on the timeline; a pass takes its receiver from rise to set as a reservation, after a minute's notice with Skip on every interface that shows it, stopping a scan or a recording (kept), a reserving plugin waiting and taking it back, the first of two overlapping passes keeping it; Follow by itself for every other satellite, its audio recorded if asked. Eight pull requests, the scheduling last (7a the engine, 7b its interface). Received only, no transmit function. Set aside: 72k or N2-4 alone; the channels alone, or composites to tick; the image without lines or map; every pass's I/Q kept, or none; schedules pass by pass, or every pass without exception; giving way to a receiver in use, or taking it without a word; Meteor-M alone scheduled; Follow by itself only with an interface open; Meteor-M within the satellites' plugin, or a scheduler per plugin; Save every pass off; documents alone, or SatDump ported; layout B, the map first. |
| 2026-12-19 | The cards that close keep their head in sight, with its close button, while their body scrolls under it, decided with the owner on mock-ups kept outside the repository: the menu and the legal notice did already; Map settings, a plugin's settings, the details at a map's foot, the Voice card and the antenna lengths', calibration's and problem report's dialogs now do too, a line appearing under the head once the body has scrolled. The close button stays the interface's cross. Every scroll bar takes one look, in every engine that lets a page style it: a thumb of 3 px in the tone on a faint rail, 4 px from the edges, the thumb wider and lighter under the pointer; Firefox takes its thin bar in the same colours, and the iPhone's Safari keeps its own. Set aside: a floating black pastille, alone or in the pinned head; a bar copied from WebKitGTK's own, without a rail; a bar shown only while scrolling. |
| 2026-12-19 | The chrome's greys and texts turn a little cool, amending 2026-12-18's warm graphite, decided with the owner on mock-ups kept outside the repository: the same greys at a hue of 215° and 6% of saturation, each token's luminance kept, so that every contrast stays as it was (#1c1e20, #232527 and #292b2f for the grounds, #ebebed and #aaaeb4 for the text). The cream accent, the screens, the waterfall's palettes and the VFO's blue stay. Set aside: today's warm graphite; 3% and 10% of saturation; a cooler cream. |
| 2026-12-19 | Decode's menu redrawn, decided with the owner on mock-ups kept outside the repository ([`plugins.md`](plugins.md), Decode and the plugin's tab): two tabs, Decoders and Options, the Suggestions switch and the Units on the second; a line per decoder in one block, its icon, the object that it decodes (an aeroplane for ADS-B, a pin for APRS, a satellite, a picture for SSTV, a thermometer for the ISM sensors, a ship for AIS, a pager, and a cloud for Meteor-M), its name, its state and input, Show while it runs and a switch, which starts it at once where one way alone starts it on the receiver shown without reserving it, waits half way over the choices otherwise, a reservation always said before it is made, and stops it. Tabs suit the menus generally (the owner): a menu that holds several kinds of things takes them as its next change comes. Set aside: the current lines with Start…, Show and Stop; a grid of tiles; a list with the actions in a menu of their own; the icons drawn as signals, as the screens' shapes or as letters. |
| 2026-12-19 | Meteor-M's spike ([`plugins.md`](plugins.md), Meteor-M's spike's result): the three rules pass on the owner's laptop. Recording the channel costs 3.1% of one core from the receiver reserved at 1.024 MS/s; a first measure from 2.4 MS/s gave 6.4%, the core's channel filter taking all but 0.2%, and the owner chose to reserve the receiver at 1.024 MS/s, as ISM's and AIS's reservations do, rather than a compiled part. A 12-minute pass decodes in 6.5 minutes of one core in 72k and 5.6 in 80k, NumPy alone. 98.0% of the lines are found at 4 dB of C/N in 150 kHz in 72k, and 96.3% in 80k. Nothing came out of an hour of noise alone in each mode. The tab's lock and level come from the carrier's line, the samples to the fourth power, without a constellation, the owner's choice: a second demodulated costs 17 to 28 s of one core. What no public document gives of LRPT, the image packets' header, the quality factor's scaling, the 80k mode's marker and interleaver, the differential coding and Reed-Solomon's basis, comes from meteor_decode (MIT, commit e7ca456), the owner's choice, its facts read and the code written for Radiolack; the decoder takes Reed-Solomon's dual basis too. Automatic chooses the mode on 30 s in the middle of a recording rather than its first minute. Set aside: public sources alone, the image format incomplete; recording from 2.4 MS/s; a compiled part; the lock by a second demodulated, with a constellation, or a tenth of a second every ten seconds. |
| 2026-12-19 | The plugins' recordings, during Meteor-M's pull request 3 ([`plugins.md`](plugins.md), Inputs): an I/Q recording of the folder is decoded by every plugin that takes the receiver or a channel, not by Meteor-M alone, the owner's choice; it is read as fast as the decoder takes it, rather than in real time or at the user's choice; it starts from Decode's Start…, rather than from the recordings list or both; and every plugin that takes a channel records it beside its journal's Save, rather than Meteor-M alone. Pull request 3 splits in two, the engine first, the interface on mock-ups after. |
| 2026-12-19 | Meteor-M's pull request 4 in two ([`plugins.md`](plugins.md), Where Meteor-M stands), on the owner's go for the plugin: 4a, the engine, and 4b, its tab in layout A. 4a's choices, told to the owner: a Downlink setting, 137.900 MHz or its backup 137.100 MHz; no Doppler following before the scheduling's pull request 7, the demodulator taking a few kilohertz; each pass written to an unlinked file in the cache, deleted once decoded; Keep the pass's I/Q through the channel's recording of pull request 3a, which a plugin now asks for itself; a pass one image of several views, its composite and its channels, each saved in a file of its own. |
| 2026-12-20 | FT8 and WSPR, the ninth plugin, designed with the owner one question at a time ([`plugins.md`](plugins.md), FT8 and WSPR, the ninth plugin), the first of the candidates after the plugins' list: FT8 and WSPR in one plugin, `ft8`, both decoded at once, FT4 after them in the same plugin by a pull request of its own; its own channels on every FT8 and WSPR frequency of the band plan within the span, all at once, the core gaining several channels for one plugin, or the VFO's channel in USB when Listen says so, or the receiver reserved; the slots on UTC moved by the median time offset of the signals decoded, never the computer's clock, the offset shown and a warning beyond 2 s; FT8 from the protocol's paper (QEX 2020) with ft8_lib ported (MIT), WSPR written from G4JNT's description and the textbooks' Fano algorithm, WSJT-X neither ported nor copied, as Debian declares it GPL-3 without "or any later version"; a table of stations by call sign kept an hour, a journal in WSJT-X's layout, and the map with each station at its locator square's centre and a great circle from the antenna, coloured by band; the saved journal in WSJT-X's files' layouts, WSJT-X's UDP protocol sent to 127.0.0.1, its requests that would transmit refused and counted, and JSON on port 8438, all off by default; the frequencies in the four band plans from WSJT-X's and WSPRnet's public documents and IARU's where it names some; WSPR's band hopping with the receiver reserved; its tab layout A on clickable mock-ups (the map first, Stations \| Journal under it); a spike first, its rules set before the measure: a busy FT8 slot within 5 s of one core, a WSPR slot within 30 s, a band's channel from 2.4 MS/s under 8%, 90% of FT8 at −17 dB and of WSPR at −25 dB of SNR in 2,500 Hz with the clock 2 s off, nothing over an hour of noise; eleven pull requests, FT4 last. Its transmission is built and greyed, the owner's choice after the objection that it amends the decision of 2026-12-06, which left FT8 and WSPR out, "not now" ([`outputs-and-transmit.md`](outputs-and-transmit.md), Inventory): FT8's QSO as WSJT-X makes it, the six standard messages, Reply, Auto Seq and a watchdog, and WSPR's beacon on a share of the slots, on the hopping bands too, behind `transmit.ENABLED`, the station gaining a locator, empty by default. Set aside: FT4 at once, FT8 alone first, or FT4 never; two plugins; the VFO by default, its channels alone or the VFO alone; the computer's clock alone, or an offset typed; everything written from the documents, or WSJT-X ported; the stations alone on the map, or no map; the journal and JSON alone, or the journal alone; nothing greyed, the WSPR beacon alone, FT8's messages chosen by hand or a CQ alone; no band hopping, or in reception alone; IARU's documents alone, or a table in the plugin; layout B, the band's activity first. |
| 2026-12-20 | FT8 and WSPR's spike ([`plugins.md`](plugins.md), FT8 and WSPR's spike's result): the three rules pass on the owner's laptop. A busy FT8 slot of 50 stations decodes in 0.41 s of one core, a busy WSPR two minutes of 20 beacons in 5.0 s, NumPy and Python alone, and a band's channel from 2.4 MS/s costs 6.2 to 7.4% of one core. With the clock 2 s off, 91.7% of FT8's messages are found at −17 dB of SNR in 2,500 Hz and 100% of WSPR's at −25 dB. Nothing came out of an hour of noise alone in each mode. Two reworks within the spike: FT8's soft bits from the tones' amplitudes, WSPR's candidates kept down to a correlation of 0.1. WSPR's second message comes from the facts that WSJT-X's wsprcode.f90 encodes, G4JNT describing the first alone; none of its code is copied. |
| 2026-12-23 | LoRa, the tenth plugin, designed with the owner one question at a time ([`plugins.md`](plugins.md), LoRa, the tenth plugin): a generic plugin, `lora`, that reads LoRa APRS, then Meshtastic, then LoRaWAN, any other LoRa frame shown raw with its frequency, settings and level. It decrypts, with a key that the user types alone, a Meshtastic channel's or a LoRaWAN device's (its session keys, or its AppKey with the join heard), never guessing nor breaking one: this amends, for this plugin alone, the decision of 2026-12-03 that nothing encrypted is decrypted, and the roadmap of 2026-12-14, which left Meshtastic and LoRaWAN's payloads out; every other plugin keeps the rule. Meshtastic's default channel, whose key is published, gets a box of its own, unticked at first. Every known channel of the ticked formats within the span at once, as FT8's, plus one free channel typed by the user, or the receiver reserved on a Band; LoRa APRS alone ticked at first and suggested. What is decrypted shows on this computer and on the paired devices; the keys are typed on this computer alone, kept in a file that the user alone reads, never shown again nor sent to a paired device; neither goes in the log or a problem report. One tab for the three formats, a table by format, a map and a journal; a saved journal and, on 127.0.0.1, KISS for LoRa APRS and JSON for every frame, all off at first. LoRa APRS's transmission alone built and greyed behind `transmit.ENABLED`, in the clear, with APRS's five functions ([`outputs-and-transmit.md`](outputs-and-transmit.md), Inventory); nothing for the other formats. The demodulator ported from gr-lora_sdr (GPL-3.0-or-later). Semtech's patents, which Google Patents gives as active, their twenty years ending from 2030 to 2034, were put to the owner, who goes on. A spike first, its rules set before the measure: one LoRa APRS channel, SF 7 to 12 at once, from 2.4 MS/s under 12% of one core and six channels under 50%, 90% of the frames at 1 dB above the SX1276 datasheet's limit at each spreading factor with the senders 10 ppm off, nothing over an hour of noise. Set aside: LoRaWAN's headers alone and Meshtastic out; the default channel read at first, or never; one channel at a time; the content on this computer alone; LoRa APRS in APRS's tab; the decrypted never written; the three formats ticked at first; reception alone, or waiting for legal advice on the patents; the session keys alone; the span alone, without a reservation; the beacon and messages alone; the chips' own limit, or 3 dB above it. |
| 2026-12-23 | LoRa's spike ([`plugins.md`](plugins.md), LoRa's spike's result): its three rules pass, set before the measure. One LoRa APRS channel takes 7.3% of one core and six channels 35.2%; at 1 dB above the datasheet's limit, 98.3% of the frames are found at SF 7 and 99.4% at least from SF 8 to 12; nothing invented over an hour of noise. Six channels at once stand, their filters sharing one transform of the receiver's samples (`dsp.FilterBank`), needed to pass, the existing filters' outputs unchanged. |
| 2026-12-26 | The second round of the plugins' audits, of FT8, FT4 and WSPR, Pagers, LoRa, and Meteor-M with the scheduled passes: the owner's answers. **FT8, FT4 and WSPR**: FT4's frequencies on 80, 40 and 20 m are WSJT-X's, 3.575, 7.0475 and 14.080 MHz, taken as facts, the one exception to [`band-plan.md`](band-plan.md)'s rule that no other program's band plan is a source; unticking the band hopping while it holds the receiver stays refused, the message saying to release the receiver first; contest and DXpedition messages, and WSPR's with a prefix or suffix, are not read, which README.md says. **Scheduled passes**: each imaging satellite has a downlink of its own, the plugin's Downlink put back after the pass; a pass skipped for an overlap stays skipped, its end received only when Schedule asks for it; Follow stopped during its pass may be taken up again, and Skip gives the receiver back; without an interface open, the receiver closes after a Meteor-M pass once its image is decoded and saved, and opens again at the next, what the user started going on; a pass skipped because its receiver was missing or refused it may be taken while it lasts; a pass's image says when its orbital elements are more than 7 days away, and is no longer placed beyond 21; and Radiolack may read the list of the USB receivers from sysfs at a pass's rise, to find the one ticked by its serial number after a start with `--rtl-sdr` alone, which amends the decision of 2026-11-22: once, only when no radio matches, no receiver opened, the pass skipped as before where several are plugged in. **Pagers**: a POCSAG page that the transmission's clean end closes is shown too, every codeword passing; a page without a message is shown only when its address came without a bit corrected; a FLEX message whose check fails is dropped, the tab counting those dropped, as no real FLEX signal has confirmed that check; Listen comes back as it was after a recording; Only these addresses also clears the others' pages already shown; FLEX's long addresses are not decoded, which README.md says; long messages wrap, and an address's card shows its message whole. **LoRa**: a Meshtastic position that its node rounded has a hollow mark, says within what distance it holds, and shows its cell while the node is selected; a node heard via the internet stays in the table, marked, and off the map; a long name is cut in the table and the journal and whole in its card. The changes of look were approved on mock-ups, Pagers', LoRa's and Meteor-M's. |
| 2026-12-27 | NAVTEX and the weather fax, the eleventh and twelfth plugins, designed with the owner one question at a time ([`plugins.md`](plugins.md), NAVTEX, the eleventh plugin, and Weather fax, the twelfth plugin): two plugins, NAVTEX first, both received only, nothing built yet. **NAVTEX**: 518, 490 and 4209.5 kHz, every one within the span at once, plus a frequency typed by the user; a line per message, its repeats updating it with the best copy, the lost characters marked and never guessed; the probable station named from a shipped list, the nearest of its letter to the antenna, which the user may rename, and a map of the stations heard; a message kept three days, in memory; a saved text journal and a JSON output on 127.0.0.1, both off at first. **The fax**: one station at a time, from a shipped list or its frequency typed, on its own channel, or the VFO's audio; a chart shifted and straightened by hand; SSTV's gallery. Its sending, which an amateur licence allows on the amateur bands, is left out by the owner's choice, an exception to the decision of 2026-12-06: SSTV already sends images, greyed. For each, a spike whose rules are settled with the owner before the measure, a mock-up of its tab, then the code. Set aside: one marine weather plugin; the three frequencies alone, or a box per shortwave frequency; the messages as they come; the station's letter alone; the fax by the VFO alone; its automatic framing alone. |
| 2026-12-27 | NAVTEX's tab, approved on a mock-up as it was drawn ([`plugins.md`](plugins.md), NAVTEX's tab): the map of the stations heard above Messages \| Journal, the messages in one table by type, a message's whole text in its card, the lost characters marked, and a message without its whole identity in the journal alone. NAVTEX may reserve the receiver, as AIS's and FT8's plugins do. Each new plugin has a session of its own, which the orchestrator starts and follows (AGENTS.md, Several sessions at once). |
| 2026-12-27 | The weather fax's tab, approved on a mock-up, on a desktop and an iPhone: the chart being received as it comes, the gallery, and Shift and Straighten under the chart, kept with it for every client and reversible; on the iPhone, the buttons never over the chart ([`plugins.md`](plugins.md), Weather fax, the twelfth plugin). The fax may reserve the receiver, as AIS does, and its list gives a suggestion, only while the VFO is within 3 kHz of one of its stations. Set aside: no suggestion, as the band plans name no fax, and one whenever a station lies within the span. |
| 2026-12-28 | ACARS, the thirteenth plugin, designed with the owner one question at a time ([`plugins.md`](plugins.md), ACARS, the thirteenth plugin): the messages between aircraft and their airlines, the second plugin of private correspondence, received only, nothing built yet. One plugin, classic ACARS first, then VDL Mode 2 in the same table; two views, Messages then Aircraft; the text always as received with its type in words, the public formats read further, the out, off, on and in times, then the controllers' messages and the position reports ported from libacars (MIT), with a map that shows once a position came; every known channel within the span at once, plus one free frequency, the VFO free, the receiver reservable. In one lot: the private family's rules as Pagers'; only messages whose check passes, their blocks joined, the retransmissions counted; 1,000 messages and an aircraft kept an hour; names given by the user; Only these aircraft, empty at first; a text journal and a JSON output on 127.0.0.1, port 8441, both off at first; no link with ADS-B at first; no transmission, not even greyed, as no amateur licence allows it. ARINC 618 being sold, the framing comes from public documents and open decoders' facts; acarsdec, GPL-2.0-only, is not ported. A frequency enters a band plan only from an official document, which the three regions have. A spike first for each of the two signals, its rules settled with the owner before the measure, and a mock-up before the tab's code. Set aside: classic ACARS alone, or both at once from the first version; the aircraft alone, or the messages alone; the text alone, without a map; the airlines' own formats read by deduction, which could show wrong positions; the VFO's channel alone; no free channel. |
| 2026-12-30 | ACARS's tab, approved on a mock-up as it was drawn ([`plugins.md`](plugins.md), ACARS's tab): Messages, then Aircraft; each message's text as sent under its aircraft and its type; a message without a text on one dimmed line; a message that lacks a block shown, `[part missing]` where the block never came. |
| 2026-12-30 | ACARS's out, off, on and in times, approved on a second mock-up as it was drawn ([`plugins.md`](plugins.md), ACARS's tab): said in words above a message's text, and in the aircraft's card with its route. Read under four labels alone, QP, QQ, QR and QS, which two open decoders lay out alike, as no public document gives their layout; the others stay text, and a time shows as sent, without UTC. ACARS's own icon in Decode, a message with an aircraft in it. |
| 2026-12-30 | ACARS's position reports and map, approved on a third mock-up as it was drawn ([`plugins.md`](plugins.md), ACARS's tab): the reports that aircraft send to control centres (ADS-C), ported from libacars (MIT), said in words above a message's text and in the aircraft's card, "Emergency" first when one signals it. The map shows once a position came, above Messages \| Aircraft, and last on a phone, Messages \| Aircraft \| Map, the messages staying first. The controllers' messages follow in a pull request of their own. Set aside: the map first on a phone. |
| 2026-12-30 | ACARS's controllers' and pilots' messages (CPDLC), approved on a fourth mock-up as it was drawn ([`plugins.md`](plugins.md), ACARS's tab): in words above a message's text, a phrase a line, with the message that each answers when it came, a pilot's call for help in amber, and in the aircraft's row and card. The phrases are those that ICAO publishes; their coding is ported from libacars (MIT). A message that does not read whole shows as received, never in part. |
| 2026-12-31 | VDL Mode 2 in ACARS, approved on a fifth mock-up as it was drawn ([`plugins.md`](plugins.md), ACARS's channels and ACARS's tab): a box per channel, those of the band plan in use alone; six decoded at once, those that the user ticks, the first six from 136.975 MHz down at first, the tab naming in amber those left out beyond; one more frequency decoded over both links; a reserved receiver set to one link, as its setting Band chooses, the two lying 5 MHz apart; the aircraft's ICAO address in its card. Set aside: every channel at once, the limit of six raised. |
| 2027-01-02 | ACARS's Aircraft list says in words what an aircraft's latest message reports, its position or a time of its flight, as Messages does, without the next waypoint ([`plugins.md`](plugins.md), ACARS's tab); the text as received stays in the card. |

## Scope

In scope, across the milestones below:

- Receivers: RTL-SDR through rtl_tcp first, shortwave included (direct
  sampling, a tuner that covers it, or a converter), then SoapySDR devices.
- Frequencies: the whole range of the receiver, tuned to the hertz; the view
  and the band plan cover 0 Hz to 10.5 GHz whatever the receiver.
- Display: spectrum and waterfall with zoom and pan, past the receiver's span
  with a receiver that tunes, palettes, averaging, peak hold, a band plan
  strip and bookmarks on the spectrum.
- Reception: one VFO (NFM, AM, USB, LSB, CW, and WFM from v3) with filter
  width, squelch and AGC; later synchronous AM, a notch, a noise blanker and
  DRM. More VFOs only if a later need shows up; several receivers at once
  come as a milestone.
- Scanners: peak detection, sweep across several receiver windows, memory scan
  over bookmarks.
- Recording, from v3: the audio and the receiver's raw I/Q, on demand.
- Band plans: Europe first (ITU Region 1, with the IARU Region 1 amateur
  plans), with named channels and known frequencies, then the other regions.
- Remote access: control and audio over the local network.
- A service on a computer next to the receiver, from v3.
- Plugins: decoders that Radiolack ships, tied to the band plan, ADS-B
  first ([`plugins.md`](plugins.md)).
- Language: English only.

Out of scope:

- Transmitting, in any form, whatever the receiver can do, while
  `radiolack.transmit.ENABLED` is False: the functions an amateur
  licence allows are built behind it and shown greyed
  ([`outputs-and-transmit.md`](outputs-and-transmit.md), 2026-12-06).
- Tuning below one hertz.
- Transcribing what is heard.
- Receivers attached to phones, and native mobile apps.
- Opening a receiver to anyone on the internet (a public WebSDR).
- Driving other radio programs.
- Decrypting what is encrypted, but in LoRa's plugin with a key that
  the user types, or the published one of Meshtastic's default channel
  while its box is ticked (2026-12-23); never guessing or breaking a key.

Dropped from the current code: the VHF airband explorer and its Gqrx bridge.
Their migrated history in `data/` stays untouched; it is never written,
replaced or deleted. What the new engine reuses from that code is summarised
in [`lessons.md`](lessons.md).

## Compatibility targets

| Area | Targets |
| --- | --- |
| Desktop app | Linux x86_64 first, as a desktop application or, from v3, as a service without a display next to the receiver, used only through the web UI. Windows 10/11 and macOS (Apple silicon and Intel) for the public release. Proposed later: the service on Linux arm64 (Raspberry Pi next to the antenna). |
| Remote clients | Safari on iOS and iPadOS, Chrome, Edge and Firefox on desktop and Android, Safari on macOS: current and previous major versions. |
| Receivers | RTL-SDR (R820T and R828D tuners, RTL-SDR Blog V3 and V4) first, then SoapySDR devices (Airspy, HackRF, SDRplay, LimeSDR, PlutoSDR). |
| Language | English only, whatever the system language. |

## Architecture

```mermaid
flowchart LR
  subgraph app ["Radiolack desktop app"]
    src["Source: rtl_tcp, SoapySDR"] --> dsp["DSP: FFT, channel, demodulators"]
    dsp --> scan["Scanners"]
    dsp --> srv["Web server: HTTP and WebSocket"]
    scan --> srv
    srv --- store[("Settings, bookmarks, observations, recordings")]
    srv --- win["Native window: web UI"]
  end
  rx[("SDR receiver")] --> src
  srv -.-|"LAN, HTTPS, access code, only when enabled"| remote["Phone, tablet or other computer: same web UI"]
```

### Components

- **Engine** (Python 3.11+, asyncio, NumPy). It owns the receiver and all
  state.
  - Sources: an rtl_tcp client, with an rtl_tcp child process that Radiolack
    starts on a free local port; SoapySDR later; synthetic I/Q generated in
    memory for tests and demos (never recorded). The Receiver menu switches
    between them while Radiolack runs.
  - DSP: display FFT (window, averaging, peak hold), channel extraction (mix
    and decimate), NFM, AM, USB, LSB, CW and, from v3, WFM demodulators,
    squelch, AGC, audio resampling.
  - Scanners: peaks, sweep, memory.
  - Storage: settings, bookmarks, band plans and observations in the
    platform's directories (XDG on Linux, AppData on Windows, Application
    Support on macOS), and from v3 the recordings, apart from the settings.
  - Server: aiohttp, for HTTP and WebSocket in one dependency. It serves the
    UI files and, per client, spectrum rows (uint8 dB values), audio, state
    updates (JSON) and commands.
- **UI** (JavaScript ES modules, served as they are: no build step). Types
  live in JSDoc comments and TypeScript checks them without producing files;
  nothing else needs Node. No UI framework at first, like the mockup; revisit
  if the menus grow complex. WebGL2 spectrum and waterfall, AudioWorklet
  playback behind a jitter buffer, mouse, keyboard and touch input. The
  files ship inside the Python package as they are.
- **Desktop shell**: a native window that shows the UI served by the local
  engine on the loopback interface. On Linux it is the system's WebKitGTK
  through PyGObject (spike 1). Windows and macOS shells are chosen before v4,
  with pywebview (WebView2, WKWebView) as the candidate. Where no native
  window is available, `radiolack --ui browser` opens the UI in the default
  browser.
- **Packaging**: on Linux, a Debian package (`packaging/build_deb.py`) that
  installs the Python package for the system's Python 3, with the
  `radiolack` command and its manual page, a menu entry, an icon, from v3
  the service's systemd unit, which it never enables, its changelog and its
  licence notice, and depends on the system's aiohttp, NumPy, PyGObject,
  GTK 3 and WebKitGTK. Its build is reproducible, and
  GitHub Actions publishes it with each release (`release.yml`). The macOS
  and Windows installers come with their shells (spike 5).

### Behaviour rules

- One receiver state is shared by every client: frequency, mode, filter,
  squelch, gain and scanners. A change from any client reaches the others at
  once, and the last change wins.
- View settings stay on each device: zoom, palette, spectrum height, volume
  and mute. The engine keeps the latest for the next interface to open: one set
  for this computer's interfaces, and one for each paired device, which
  starts from this computer's (decided on 2026-11-12).
- The engine sends audio only to clients that turned it on, and encodes each
  format once whatever the number of clients.
- Settings live in the engine. Security settings (remote access, access code)
  and the recordings folder can only be changed from this computer's
  interfaces: the window, or a browser on 127.0.0.1.
- Remote access, scans and recordings are off at each start: they run only
  once an interface starts them, this computer's alone for remote access,
  or an option given at start does (`--remote` or `--scan`), and whether
  they run is never saved.

### Remote access

- Off by default. When turned on, the engine also listens on the local
  network, over HTTPS only.
- The app generates an access code (no password to invent). A device enters
  it once and keeps a session; "New code" signs every device out. Failed
  attempts are rate-limited.
- Settings list the paired devices, show which are connected, and forget one
  on request.
- From outside the home: through a VPN (Tailscale, WireGuard). Radiolack never
  asks the user to forward a port on their router.
- From v3, remote access follows the computer's private addresses while it
  is on, such as those of a VPN that comes up after it.
- Remote clients need HTTPS anyway: browsers allow AudioWorklet, the wake lock
  and app installation only on secure pages. Radiolack's own local
  certificate authority, installed once per device, provides it (spike 3,
  decided on 2026-11-11).

### Audio path

- v0: the engine sends 16-bit PCM over WebSocket to the local window, which
  plays it with an AudioWorklet. The local window uses the same path as remote
  clients, so v1 only adds compression and the network hop.
- v1: PCM (192 kbit/s for 12 kHz mono), on the local network and through a
  VPN, where a device's whole stream needs about 0.3 Mbit/s. Opus, at about
  32 kbit/s, decoded by WebCodecs or by a WebAssembly decoder where
  WebCodecs lacks Opus, comes only if a mobile link shows dropouts (decided
  on 2026-11-12).
- v3: in WFM, 32 kHz PCM (512 kbit/s), which holds broadcast's 15 kHz of
  audio; 12 kHz in the other modes.
- iPhone with the screen locked: Safari may interrupt Web Audio when the
  screen locks or the page goes to the background. With Safari's "playback"
  audio session (`navigator.audioSession`), which iOS also plays with the
  ringer switch on silent, the owner's iPhone kept playing with the screen
  locked (spike 2, 2026-11-12), so a plain audio stream played by an
  `<audio>` element, which iOS keeps playing at the cost of a few seconds of
  delay, is not needed.

### Privacy

- No telemetry and no account. Radiolack talks only to the receiver, to the
  clients the user lets in and, for its update check, which About can
  turn off, to its APT repository.
- From the plugins' milestone, two network options, off by default and
  changed only from this computer: the map's online tiles, which
  Radiolack fetches and caches, and the satellites' orbital elements
  ([`plugins.md`](plugins.md)).
- No browser data on disk: the window's WebKit context is ephemeral, and the
  engine saves what the interface needs with the settings.
- Recordings, from v3, stay on the computer that receives, readable by its
  user only, until an interface downloads or deletes them.
- Problem reports leave only through the user: Radiolack shows the report,
  which the user reads, then copies or submits as a GitHub issue from their
  own browser and account. No error report goes out by itself. Ideas and
  questions take the same way: About's links open GitHub in the user's
  browser, only when the user follows them.
- Nothing personal in the repository: no owner-specific frequencies, places or
  call signs in code, examples or tests.

## Milestones

### v0: local desktop app (Linux)

Goal: replace Gqrx for the owner's daily listening on 2 m and 70 cm.

- Engine and native window; rtl_tcp source; sample rate, centre frequency,
  gain, PPM correction and DC removal.
- Spectrum and waterfall with the mockup's interactions (mouse, keyboard and
  touch).
- One VFO: NFM, AM, USB, LSB and CW, filter width, squelch, audio on the
  computer.
- Bookmarks and the band plan: all frequencies, with the IARU Region 1 plans
  inside the amateur bands.
- Settings panel with persistence; English interface.
- Debian package with a menu entry and an icon.
- Tests without hardware: DSP on synthetic I/Q; engine and server over local
  sockets on ephemeral ports; UI tests in Chromium, Firefox and WebKit
  (Playwright); CI updated with job timeouts and cancellation.

Done when the owner confirms on their computer that Radiolack, installed from
its Debian package, starts from its menu entry, shows the live band, tunes a
local repeater with clean audio and remembers its settings, and when every
test passes in CI.

Accepted on 2026-11-10, with one check left. Installed from the Debian
package of v0.2.0, Radiolack started from its menu entry, showed the live
band from an RTL-SDR behind an rtl_tcp server on the local network,
remembered its settings across a restart and played voices in AM on the
airband; every test passed in CI. No analog voice was on the air in NFM:
the only active repeater carried digital voice (4FSK at 4800 symbols per
second), which the NFM demodulator rendered faithfully, its audio reaching
full scale, but which Radiolack does not decode. Left to check: an analog
NFM voice, clean and without saturation on loud passages; a fault found
there gets a fix release.

### v1: remote access

- Settings > Remote access as in the mockup: HTTPS, access code, connected
  devices.
- Remote clients: the same UI, touch input, shared receiver, a volume per
  device; PCM audio, and Opus only if a mobile link shows dropouts (decided
  on 2026-11-12). The engine keeps each device's interface settings apart
  (v0 keeps one set).
- iPhone: listening with the screen on and with the screen locked (spike 2:
  Safari's playback audio session).
- Use from outside the home (decided on 2026-11-12): Radiolack runs next to
  the receiver without a window, `--remote` turns remote access on there,
  devices reach it through the user's VPN, and remote devices get a lighter
  spectrum.

Done when, from the owner's iPhone on the home Wi-Fi, the owner can tune and
listen with less than half a second of delay, and no device connects without
the code.

Accepted on 2026-11-15. Installed from the Debian package, Radiolack turned
remote access on from Settings; the owner's iPhone paired with the code,
stayed paired when Safari opened again, and was refused, with no
interface, after a wrong code in a private tab. On the home Wi-Fi, the
iPhone and the computer played the same voice with no delay the owner could
hear, a tap on the iPhone tuned the computer's window within half a second,
and each kept its own palette. Through the VPN, a slight delay between the
two is expected.

### v2: scanners

Designed with the owner on 2026-11-12 (see Decisions).

- Detection in the engine: one list of signals for every interface, with
  Tune and Ignore, and marks on the spectrum.
- Memory scan in the engine: every ticked bookmark of the receiver's span
  watched at once, a stop on the active one, then on again after the resume
  time; with a receiver that tunes, the bookmarks outside the span too,
  window after window.
- Sweep across the receiver windows of a range, with an RTL-SDR.
- Observations kept across restarts, in a History tab, apart from the
  airband explorer's history.
- Scans started and stopped from any interface, paired devices included,
  which go on without any interface.

Done when, on the owner's computer with the receiver, every interface shows
the same signals, a memory scan started from the iPhone stops on an active
bookmark and goes on with the iPhone locked, a sweep lists the channels
active across a band and brings the receiver back, the History tab keeps
what was detected across a restart, and every test passes in CI.

Accepted on 2026-11-30, with Radiolack 0.29.4 and every test passing in
CI. A memory scan started from the iPhone stopped on an active bookmark,
resumed after the transmission, visited a bookmark outside the span and
went on for five minutes with the iPhone locked; the History kept its lines
and counts across a restart (2026-11-19, with 0.16.1). The sweep, a range
scan since 0.19.0, stepped an RTL-SDR read through SoapySDR across 118 to
137 MHz for three passes, listed the active channels in Signals and the
History, and brought the centre frequency and the VFO back. The computer
and the iPhone showed the same signals, sorted by frequency since 0.17.0,
and an Ignore or a Restore on the iPhone reached the computer. The first
checks, on 2026-11-19, had found the list hard to follow while its rows
moved, and the sweep listening to no signal: the signals scan and the list
sorted by frequency answered them.

### v3: next to the receiver

Designed with the owner on 2026-11-14 (see Decisions).

- WFM: mono, with a 50 µs de-emphasis and audio at 32 kHz.
- `--scan memory|sweep`: a scan at each start, without any interface.
- Remote access that follows the computer's addresses.
- The service: a systemd unit that the Debian package installs and never
  enables, under a dynamic user in systemd's sandbox, with remote access and
  a fixed local port for SSH tunnels, restarted after an upgrade.
- Recording on demand: the audio (WAV) and the raw I/Q (SigMF), with a
  Recordings list, Download and Delete, on every interface.

Done when, on a computer next to the receiver, without a display, Radiolack
installed from its Debian package runs as the service from boot without
anyone logged in; the owner's iPhone and laptop pair with it and listen at
home and through the VPN, and the laptop reaches its Settings through an SSH
tunnel; a scan given by `--scan` runs again after a restart; WFM plays a
broadcast station cleanly; audio and I/Q recordings started from the iPhone
download on the laptop, where the I/Q opens in another SDR program at the
right frequency; and every test passes in CI.

Checked on 2026-11-14 on the owner's laptop with the receiver: the audio's
recording, made, downloaded in the window, played and deleted; a recording
of a broadcast station in WFM, which a change of mode ended, as designed;
and the recordings folder chosen in Settings. WFM played that station
cleanly, the check that WFM's pull request had left.

### Coverage and precision

Designed with the owner on 2026-11-16 (see Decisions, and
[`coverage-and-precision.md`](coverage-and-precision.md) for each pull
request's rules). It takes shortwave from "Receivers and bands", the former
v3.

Pull requests, in this order:

1. This design.
2. Exact frequencies in the interface: shown to the hertz, typed with k, M
   and G, a bookmark's frequency edited, a digit dragged, steps from 1 Hz to
   100 kHz.
3. The Automatic step follows the zoom, and the channel spacing where the
   band plan gives one.
4. Shortwave with an RTL-SDR: direct sampling switched by itself below the
   tuner's range, the RTL-SDR Blog V4's tuner, the RTL2832's AGC.
5. The 240 and 300 kS/s sample rates.
6. Antenna power, with `--bias-tee`.
7. The view visits the whole plan; nothing tunes beyond the receiver's
   reach.
8. A converter in front of the receiver.
9. The correction in hundredths of ppm.
10. Calibration on a known signal.
11. The band plan from 0 Hz to 10.5 GHz, in format 2, read a second time.
12. Named channels and known frequencies, and their display.
13. The tuner's PLL, measured on the owner's receiver when the owner asks.
14. The tuner on its grid, labelled where it sits: the centre frequencies
    placed where the tuner's error is the same everywhere (14a), and the
    driver's computation identified by Calibrate, so that Radiolack takes
    that error off (14b).

Done when, on the owner's computers with the RTL-SDR Blog V3 and its
shortwave antenna: Radiolack tunes from 500 kHz to 30 MHz by direct
sampling, plays a broadcast station in AM and an amateur contact in SSB on
shortwave, and comes back to 2 m without a setting to change; a bookmark
typed to the hertz shows and stays to the hertz across a restart, and its
frequency can be edited; the wheel steps by channel in a channelized band
and by finer steps as the view zooms in, down to 1 Hz; on the iPhone,
dragging a digit tunes by 1 Hz; the view goes from 0 Hz to 10.5 GHz, the
band strip names what is there, and a click beyond the receiver's reach
tunes nothing and says why; the line under the frequency names a channel
and a known frequency; the correction takes hundredths of ppm, and
Calibrate brings a known carrier within 2 Hz of its frequency; the PLL's
measure is recorded with what it decided, and measured again with the grid
and the computation identified it reports a spread under 10 Hz; and every
test passes in CI.
Antenna power is checked with the owner's antenna if it takes it; the
RTL-SDR Blog V4 setting and the converter are not checked on hardware.

### Any receiver

Designed with the owner on 2026-11-16
([`later-milestones.md`](later-milestones.md), as the five after it).
SoapySDR devices, for the owner's HackRF One, in reception only.

1. Spikes: the sample rates the engine holds, a device search that stays
   off the network, a reading thread that keeps up; measured on
   2026-11-18, rates up to 8 MS/s, the searches of four drivers, and a
   reading thread that lost no sample of the owner's V3 at 2.4 MS/s.
2. The SoapySDR source and `--soapy`; built on 2026-11-18 against the
   stand-in module, to check on the owner's V3 through `driver=rtlsdr`.
3. The Receiver menu's devices, and the arguments field.
4. Gains, overall and per stage, antenna choice, antenna power.
5. I/Q recordings in the device's format.
6. Package, service notes and README.md, SoapySDR's packages suggested
   and CI unchanged (Decisions, 2026-11-18).

All six built on 2026-11-18 (later-milestones.md, section 1, Where the
milestone stands). Checked on a receiver the same day: the owner's V3
through `driver=rtlsdr` opens, takes its gain and sample rates, plays WFM,
is released when idle and stops. Checked since: the correction through
SoapySDR within a few hertz (2026-11-24), the gains and settings of pull
request 4 and an I/Q recording on the V3 (2026-11-23 and 11-30), and the
RSPdx-R2 from 2026-12-04: search, antenna sockets, gains, settings, I/Q,
correction and 8 MS/s. Not yet: the service with `--soapy` and the HackRF
One.

Done when the V3 opened through SoapySDR works as through rtl_tcp, and the
HackRF One, back with the owner, is listed, tunes from 1 MHz to 6 GHz,
plays, sweeps, records I/Q that another program opens at the right
frequency, runs as the service, and never transmits.

### Listening tools

1. Spike: the cost of each tool, 6% of one core together; measured on
   2026-11-17, 3.3% together after two tools were reworked.
2. Synchronous AM.
3. An automatic notch.
4. A noise blanker.
5. The fine spectrum of the VFO's channel, in the engine and the protocol.
6. The zoom that goes on into it.

Done when, on shortwave, synchronous AM holds a fading station, the notch
removes a whistle, the blanker thins a crackle, and the zoom goes on to
less than 100 Hz across.

Built on 2026-11-18. Checked by the owner the same day: SAM on a fading
station, the notch on a whistle and the deep zoom. Left: the blanker on a
crackle, kept for when the YouLoop is back on the V3.

### Range scan

Designed in [`range-scan.md`](range-scan.md) (2026-11-20).

1. The design.
2. Listening, passes and the one-window range in the engine.
3. The Range tab, and the Signals tab without its scan.
4. Named scans, kept with their channels.

Done when a range scan of the 2 m repeaters, listening, stops on a
conversation, goes on through its windows and stops by itself after 3
passes with the receiver back; "Current window" never moves the receiver;
a named scan's channels show again after a restart; and `--scan sweep` and
`--scan signals` still start the service.

### Bookmark categories

Designed in [`bookmark-categories.md`](bookmark-categories.md) (2026-11-20).

1. The design.
2. Categories in the engine, their file and their messages.
3. The grouped list, Select, and the drag and drop with its confirmation.

Done when bookmarks dragged and moved into categories, a category's box
ticking them for the memory scan, a category renamed and one removed all
show again after a restart.

### Automatic calibration

1. The run across the band plan's standard-frequency stations, its state
   and its commands.
2. The dialog.

Done when a run on the owner's V3 finds at least two stations, when
propagation allows, and a second run after applying its proposal proposes
a change under 0.1 ppm.

Built on 2026-11-21. The dialog's checks passed (2026-11-21 to 12-02). The
criterion was met to the letter on 2026-11-24, but not in substance: the
two "stations" were the harmonics of a local oscillator, 38 ppm off, while
the 49 m broadcasters put the V3 at -4.3 to -4.8 ppm. A run on real
standard-frequency stations is still to see.

### Band plans for other regions

1. The choice of plan, the engine's setting, with the FM de-emphasis from
   the plan.
2. The Americas.
3. Asia-Pacific.
4. France, once its source's licence is read and allows it.

Done when the Bookmarks menu changes the plan on every interface at once,
WFM's de-emphasis follows it, and each file carries the record of its
second reading.

Done: the four plans built by 2026-11-22; the choice of plan and France
checked on 2026-11-21, the Americas and Asia-Pacific on 2026-11-22.

### Several receivers at once

1. Spike: two radios in one Radiolack, on the owner's two computers.
2. The radio, split from the engine, without a change in behaviour.
3. Several radios: engine, protocol, start options, each radio added in
   a process of its own.
4. The Receiver menu's radios.
5. Service notes.

Done when, with the Nooelec and the V3 on the owner's laptop, a second
interface listens on the V3 while the Nooelec's memory scan stops on a
bookmark and the History records it, two interfaces show both, and a
restart brings both back; the iPhone is the owner's to check.

Done: checked on the owner's laptop with the Nooelec and the V3 on
2026-11-22, and on the iPhone on 2026-12-02.

### DRM

1. Spike: the audio codings' libraries and licences, and real-time
   decoding of the owner's recordings. Done: [Spike 10 result](#spike-10-result-2026-12-09).
2. The second package, `radiolack-drm`, with an empty component.
3. The channel decoder, robustness mode B at 10 kHz, and a modulator for
   the tests.
4. The audio decoding.
5. The mode and its state.
6. A pull request per case: robustness mode A; modes C and D; the other
   occupancies; hierarchical modulation, dropped on 2026-12-10;
   several services.
7. The data services, then the slideshow: 7a, the packet mode and
   Journaline; 7b, MOT and the slideshow.

Done when a DRM broadcast on shortwave plays with its label on the owner's
computer, and each case of steps 6 and 7 decodes the test modulator's
signals.

### Logarithmic overview

One pull request: a bar above the band strip that shows the whole plan on
a logarithmic scale, with the reach, the span, the view and the VFO, and
frames the band that a click picks.

Done when one click on the bar frames the 40 m band, and another the 3 cm
band.

Built on 2026-11-23, one pull request, checked on the computer the same
day and on the owner's iPhone on 2026-12-02
([`later-milestones.md`](later-milestones.md), section 7, Where the
milestone stands).

### Plugins

Designed with the owner on 2026-12-03 ([`plugins.md`](plugins.md)):
Radiolack's own decoders, tied to the band plan, which turn what the
receivers hear into data.

1. The interface's design, with mock-ups, before any code: done on
   2026-12-03 (see Decisions).
2. Spike: ADS-B's decoding cost at 2.4 MS/s, and the frames it finds:
   measured on 2026-12-03, its rules settled on 2026-12-04
   ([Spike 11 result](#spike-11-result-2026-12-03)).
3. The plugins' core: done on 2026-12-04, without ADS-B nor any
   interface yet (see Decisions). Reserved receivers in the engine and
   the protocol: done on 2026-12-04, their interface the same day, after
   ADS-B. ADS-B:
   done on 2026-12-04, its results printed by `tools/watch_plugin.py`
   until its views and the offline map. The pane, its table and Decode
   on the computer (7a): done on 2026-12-04; the iPhone's (7b) next.
4. Then one plugin per step: APRS, designed on 2026-12-06 (see
   Decisions), with the plugins' local outputs and the transmit
   functions built and greyed, designed the same day
   ([`outputs-and-transmit.md`](outputs-and-transmit.md)); the
   satellites, designed on 2026-12-08 (see Decisions), the ISS first,
   with their APRS uplink built and greyed, their data and predictions
   (pull request 3) done on 2026-12-09; SSTV right after them,
   designed the same day (see Decisions), its sending built and greyed;
   then the VFO's voice transmission, a design step that amends
   [`outputs-and-transmit.md`](outputs-and-transmit.md), designed on
   2026-12-13 (its Part 3, see Decisions), behind
   `transmit.ENABLED` and greyed as its safeguards require; ISM
   sensors, designed on 2026-12-14 (see Decisions); AIS, designed on
   2026-12-15 (see Decisions), its eight pull requests merged on
   2026-12-17 (#286 to #300); the pagers, POCSAG first, designed on
   2026-12-17 (see Decisions), POCSAG and FLEX released in 0.46.0;
   scheduling with Meteor-M, designed on 2026-12-19 (see Decisions),
   its spike done the same day, its three rules met (see Decisions),
   its pull requests merged from 2026-12-19 to 2026-12-20 (#339 to
   #347) and released in 0.47.0, `swath.OFFSETS` left to fit on the
   owner's passes; then FT8 and WSPR, designed on 2026-12-20 (see
   Decisions), their transmission built and greyed, their eleven pull
   requests merged from 2026-12-20 to 2026-12-22 (#349 to #356, #358
   to #362 and #364), FT4 received in the same plugin, named FT8, FT4
   and WSPR, and its QSO greyed too ([`plugins.md`](plugins.md), Where
   FT8 and WSPR stands), released in 0.48.0; then LoRa, designed on
   2026-12-23 (see Decisions), its spike's three rules passed the same
   day, its pull requests merged the same day too (#366 to #379) and
   released in 0.49.0, LoRa APRS's transmission built and greyed
   ([`plugins.md`](plugins.md), Where LoRa stands); the fixes of the
   plugins' second round of audits (see Decisions, 2026-12-26), released
   in 0.50.0; then NAVTEX and the weather fax, designed on 2026-12-27
   (see Decisions), NAVTEX's spike's three rules passed the same day
   ([`plugins.md`](plugins.md), NAVTEX's spike's result), NAVTEX's pull
   requests merged the same day too (#419 and #421 to #423) and released
   in 0.51.0, no station received yet ([`plugins.md`](plugins.md), Where
   NAVTEX stands); the fax's spike's five rules passed the same day too
   ([`plugins.md`](plugins.md), The fax's spike's result), its pull
   requests merged from 2026-12-27 to 2026-12-28 (#426 to #429) and
   released in 0.52.0, no station received yet
   ([`plugins.md`](plugins.md), Where the fax stands); then ACARS,
   designed on 2026-12-28 (see Decisions), its spike's four rules passed
   the same day ([`plugins.md`](plugins.md), ACARS's spike's result), its
   engine built too, no aircraft received yet ([`plugins.md`](plugins.md),
   Where ACARS stands), as its tab, on a mock-up approved on 2026-12-30,
   its flights' times, its position reports with their map and what
   controllers and pilots say; VDL Mode 2's spike's three rules passed on
   2026-12-30 too ([`plugins.md`](plugins.md), VDL Mode 2's spike's
   result), and it joined the plugin on 2026-12-31, no aircraft received
   over it yet either. The map's online tiles, brought forward, are done (0.33.0, and the satellite background in 0.37.1).

Done when, for ADS-B's step: started with `--decode adsb` next to the
receivers, Radiolack shows the aircraft within reach in a table and on
the offline map, on the desktop and on the owner's iPhone; or the
spike's report closes the step and says why. For APRS's: the owner,
with the 2 m dipole on the RSPdx-R2, starts APRS from the suggestion at
144.800 MHz and sees the stations within reach in the table, the
journal and on the map, on the desktop and the iPhone, and saves a
journal that an APRS program reads. For the satellites': the owner sees
the ISS's next passes at the times a public tracker gives, gets the
notice before one, and with Follow hears its voice, or sees its packets
decoded, through the pass without touching the VFO, on the desktop and
the iPhone ([`plugins.md`](plugins.md), The satellites' done when).
For SSTV's: the owner sees, saves and downloads an image received on
14.230 MHz in USB and one of an ISS event received with Follow, on the
desktop and the iPhone ([`plugins.md`](plugins.md), SSTV's done when).

### Later milestones

- Scripting and AI agents that help script inside Radiolack,
  added on the owner's word on 2026-12-14, each designed apart before
  any code ([`plugins.md`](plugins.md), After ADS-B).
- v4, public release: Windows and macOS builds and installers, code signing,
  updates on every system, user documentation, accessibility review.
  Before it, the owner runs the whole acceptance plan (the owner,
  2026-11-23).

## Spikes and risks

| # | Question | Why it matters | When |
| --- | --- | --- | --- |
| 1 | Does the native window (WebKitGTK) draw a full-screen WebGL2 waterfall smoothly and play AudioWorklet audio at a low CPU cost on the owner's laptop? | It chooses the desktop shell. | Done: yes, within the limits below. |
| 2 | How does an iPhone keep listening with the screen locked? | The owner's phone; Safari interrupts Web Audio in the background. | Answered on 2026-11-12: with Safari's playback audio session, the owner's iPhone keeps playing with the screen locked. |
| 3 | Which HTTPS setup can a non-expert complete on an iPhone and on Android: a local certificate authority installed once per device, Tailscale certificates, or a certificate the user provides? | Remote clients need a secure page, and installing a certificate on iOS takes several steps. | Decided on 2026-11-11: a local authority limited by name constraints (see Decisions); to check on the owner's iPhone. |
| 4 | Python DSP load with scanners at 2.4 MS/s. | Measured on an i7-7500U: display FFT and one NFM channel take about 15% of one core, 23% with four channels. | Answered on 2026-11-12: the scanners need no channel of their own. Detection reads the FFTs that the engine computes anyway, 0.4 ms per averaged array about three times a second, and the memory scan reads its bookmarks' channels there, 0.08 ms per block for 200 bookmarks: together under 1% of one core, against 4.0 ms per block of 1/30 s, 12%, for the engine itself (its FFTs, one NFM channel and the audio). |
| 5 | Packaging Python, NumPy and drivers for Windows and macOS, including the WinUSB driver on Windows. | Public release. | Before v4 |
| 6 | Does a carrier's measured frequency move with the centre frequency, as the tuner's PLL steps predict from the driver's code? | It decides whether Radiolack places its centre frequencies where the PLL is exact. | Answered on 2026-11-16: yes. The carrier moves by 203 Hz across centre frequencies 48 kHz apart, as the driver's older computation predicts within 0.13 Hz ([Spike 6 result](#spike-6-result-2026-11-16)). Placing the centre frequencies does not make that computation exact: decided the same day, the grid and the compensation (see Decisions). |
| 7 | Which sample rates above 3.2 MS/s does the engine hold under 50% of one core? Does a SoapySDR search by driver stay off the network? Does a Python thread read 2.4 MS/s without losing samples? | They set the rates offered, the drivers listed and where the reader runs. | Answered on 2026-11-18 on the owner's laptop: the engine and the samples' intake hold 4 to 8 MS/s under 50% of one core back to back, 33 to 38% at 8 MS/s in two measures, and 10 MS/s, 48 to 54%, on the limit, is not offered; the searches of `hackrf`, `airspy`, `lime` and `bladerf` make no socket, `airspyhf` stays by its code and `sdrplay` waits for its module; and a thread read the owner's V3 at 2.4 MS/s for 60 s without losing a sample, so the reader stays a thread. Paced as a receiver delivers its blocks, the engine takes a third to 45% of one core at every rate on that laptop, whose processor slows down between blocks, and a few blocks take longer than their 33 ms, most at 8 and 10 MS/s: 8 MS/s is to confirm on the RSPdx-R2 ([Spike 7 result](#spike-7-result-2026-11-18)). On 2026-12-04, on the owner's RSPdx-R2, the `sdrplay` search made no socket, and a thread read it at 8 MS/s for 60 s without losing a sample, the engine's processing at 32% of one core: `sdrplay` joins the drivers listed, and 8 MS/s is confirmed. |
| 8 | What do synchronous AM, the notch, the blanker and the fine spectrum cost? | 6% of one core together. | Answered on 2026-11-17: 3.2 to 3.3% of one core together on the owner's laptop, against 12.5% for the engine itself, once synchronous AM and the blanker, over their 1.5% each, were reworked once; the blanker stays at its share, 1.40 and 1.54% in two measures, and is kept with that cost, by the owner's decision of 2026-11-16 ([Spike 8 result](#spike-8-result-2026-11-17)). |
| 9 | Do two radios run in one Radiolack under 60% of two cores without the audio running dry? | Otherwise each radio gets a process of its own. | Measured on 2026-11-22: yes on the computer next to the receivers, 29% of two cores, the audio never short; on the owner's laptop, busy with its desktop, not quite: in two ten-minute measures of three, one listener ran dry once, and one 10 s window reached 64% of two cores. Two radios in a process each ran there as one radio alone does ([Spike 9 result](#spike-9-result-2026-11-22)). Decided the same day: a process per radio (see Decisions). |
| 10 | Which libraries decode DRM's audio codings under a licence that fits, and does a real broadcast decode in real time? | The DRM milestone goes on, or closes on the report. | Answered on 2026-12-09: AAC through Debian's `libfaad2`; xHE-AAC only where FFmpeg is 7.1 or later; two broadcasters recorded by the owner decode in about 5% of one core with the Viterbi compiled. The milestone goes on. |
| 11 | Does a Python decoder hold ADS-B at 2.4 MS/s, finding its frames and nothing that was not sent? | ADS-B is the first plugin, on a receiver of its own; otherwise a compiled part, or APRS first. | Measured on 2026-12-03 on the owner's laptop and the computer next to the receivers, its rules settled on 2026-12-04: nothing decoded that was not sent; at 2.4 MS/s, 69% of the frames 12 dB over the noise found, 83% with one bit corrected, against 95%, and 98.7% from 15 dB, where 3.2 MS/s finds 98.3% at 12 dB; 8.2 and 6.0% of one core back to back, but 34.6% paced on the laptop, whose processor slows down between blocks; read back to back, at 15 dB, the decoder passes, and ADS-B stays Python ([Spike 11 result](#spike-11-result-2026-12-03)). |
| 12 | Does a Python decoder hold APRS's AFSK, from the VFO's audio and from a channel of its own, finding its packets, nothing that was not sent, and nothing lost to the squelch? | APRS, the second plugin, in Python. | Measured on 2026-12-06 on the owner's laptop, its four rules passing at the first measure: 0.82% of one core from the VFO's audio, 6.19% from its channel at 2.4 MS/s; 100% of the packets at 12 dB of C/N, both ways, the automatic squelch losing none; nothing returned that was not sent, over an hour of noise alone too. The ISS's Doppler needs a channel 20 kHz wide, a setting of its own ([`plugins.md`](plugins.md), Its spike's result). |

### Spike 1 result (2026-11-08)

A test page drew a WebGL2 waterfall (2048-bin rows, one per frame) under a
spectrum trace and ran a silent AudioWorklet, measured for 10 s after a 2.5 s
warm-up on the owner's laptop: i7-7500U, Intel HD 620 with Mesa 22.3.6,
Wayland, 59 Hz screen at scale 2. WebKitGTK 2.50.6 ran through PyGObject;
Chromium ran in app mode. CPU covers the whole process tree.

| Shell | Drawing size (device px) | Frames/s | 95th percentile frame | CPU (one core) | Audio |
| --- | --- | --- | --- | --- | --- |
| WebKitGTK, default policy | 3200 × 1662 | 52.2 | 26 ms | 57% | suspended |
| WebKitGTK, autoplay allowed | 3200 × 1662 | 50.6 | 28 ms | 82% | 48 kHz |
| Chromium | 2760 × 1628 | 57.2 | 19 ms | 84% | 48 kHz |
| WebKitGTK, autoplay allowed | 2400 × 1400 | 58.9 | 21 ms | 52% | 48 kHz |
| Chromium | 2360 × 1308 | 58.9 | 16.8 ms | 36% | 48 kHz |

- Both shells draw on the GPU. Up to about 3.4 million device pixels both
  keep up with the screen; at 5.3 million WebKitGTK drops to about 51
  frames/s while Chromium holds 57.
- At the same size Chromium uses less CPU (36% against 52% of one core).
- WebKitGTK keeps an AudioContext suspended until a user gesture, unless the
  web view is created with a policy that allows autoplay (WebKitGTK website
  policies, which can only be set when the view is created).

The mockup itself, served by the v0 skeleton in that window (1280 × 800 CSS
px, scale 2), runs at about 20 frames/s: its frame callback takes 40 ms, of
which 30 ms go to 2D-canvas `stroke()` calls for the spectrum traces and 7 ms
to `fill()`. In Chromium the same callback takes 2.5 ms.

Consequences:

- v0 uses WebKitGTK through PyGObject directly: system packages on Linux, no
  extra Python dependency, and control over options that must be set when the
  view is created, such as the autoplay policy.
- The UI draws the spectrum and the waterfall with WebGL2, not with 2D-canvas
  paths.
- The UI keeps its drawing buffers at about 3.4 million device pixels or less
  on large HiDPI windows, and starts audio on the first user gesture wherever
  autoplay is blocked, as remote browsers require anyway.

### Spike 6 result (2026-11-16)

Measured with `tools/measure_pll.py` (coverage-and-precision.md, pull
request 13) on the owner's RTL-SDR Blog V3 (R820T tuner), through rtl_tcp
of rtl-sdr 0.6.0 as Debian 12 packages it (upstream commit 2659e2d), at
2.4 MS/s, without correction, after ten minutes of warming up. The VFO
stayed on one steady, continuous carrier near 111 MHz, 55 dB above the
noise, measured in AM through a 6 kHz filter; the tuner's divider there
is 16, the one it uses at 145 MHz.

- **The error is there.** Over 40 centre frequencies 1.234 kHz apart, the
  carrier moved by 200 Hz in all, from -104.0 to +96.1 Hz, and by 203 Hz
  with the eight centres of the second sweep. The crystal drifted by
  1.7 Hz over the run, 0.4 Hz at most between two measures of the first
  centre, which the offsets leave out.
- **It follows the driver's older computation**, the one of rtl-sdr up to
  2.0.1, within 0.13 Hz at every one of the 53 measures, once the tuner's
  oscillator is taken as the centre frequency plus 3.57 MHz. The newer
  computation, of rtl-sdr 2.0.2 and later, misses 31 points of 48 by more
  than 5 Hz, by up to 110 Hz.
- **The oscillator is the centre plus 3.57 MHz at every sample rate**, not
  the intermediate frequency that the driver computes from the sample
  rate (1.815 MHz at 2.4 MS/s), which the tool assumed: short runs at
  1.024 and 2.56 MS/s gave the same offsets, within 0.14 Hz of the same
  prediction. The driver's code says why: Radiolack sends rtl_tcp's
  command 0x09 with 0, direct sampling off, after the sample rate, and
  `rtlsdr_set_direct_sampling` then starts the tuner again, which puts its
  intermediate frequency back to 3.57 MHz and its filter back to the
  widest, whatever the sample rate asked for before. The tool therefore
  answered "follows neither prediction": its verdict came from the wrong
  oscillator, and the figures here were computed again from its table.
- **By the rule fixed beforehand**, a spread of 30 Hz or more that follows
  one of the predictions, pull request 14 is built. As designed it cannot
  be: the older computation is exact only where the tuner's
  voltage-controlled oscillator is a multiple of 57.6 MHz, every 3.6 MHz
  of the tuner's oscillator near 145 MHz, more than the span, not every
  112.5 kHz. Since the computation predicts the tuner to a fraction of a
  hertz, Radiolack could instead compute where the tuner truly sits and
  label its samples with that; it would have to know which computation
  the driver in use runs. Decided the same day: the grid, which makes the
  error the same at every centre frequency, and that compensation
  (coverage-and-precision.md, pull request 14).

The first sweep, the centre frequency counted from the first one, and
where each computation puts the carrier with the oscillator at the centre
plus 3.57 MHz; the carrier's own frequency is left out:

| Centre, from the first (Hz) | Carrier moved (Hz) | Older computation (Hz) | Newer computation (Hz) |
| --- | --- | --- | --- |
| +0 | +0.0 | +0.0 | +0.0 |
| +1234 | +25.5 | +25.5 | +25.5 |
| +2468 | -58.8 | -58.9 | -3.9 |
| +3702 | -33.3 | -33.4 | +21.6 |
| +4936 | -7.8 | -7.8 | -7.8 |
| +6170 | +17.6 | +17.7 | +17.7 |
| +7404 | +43.2 | +43.2 | -11.8 |
| +8638 | -41.2 | -41.2 | +13.7 |
| +9872 | +94.2 | +94.2 | +39.2 |
| +11106 | +9.8 | +9.8 | +9.8 |
| +12340 | +35.3 | +35.3 | +35.3 |
| +13574 | +60.8 | +60.8 | +5.9 |
| +14808 | -23.5 | -23.5 | +31.4 |
| +16042 | +1.9 | +2.0 | +2.0 |
| +17276 | +27.4 | +27.5 | +27.5 |
| +18510 | -56.9 | -56.9 | -2.0 |
| +19744 | +78.5 | +78.5 | +23.5 |
| +20978 | -5.8 | -5.9 | -5.9 |
| +22212 | -90.2 | -90.2 | +19.6 |
| +23446 | +45.1 | +45.1 | -9.8 |
| +24680 | +70.7 | +70.6 | +15.7 |
| +25914 | +96.1 | +96.1 | +41.2 |
| +27148 | +11.8 | +11.8 | +11.8 |
| +28382 | -72.6 | -72.6 | +37.3 |
| +29616 | +62.8 | +62.8 | +7.8 |
| +30850 | -21.6 | -21.6 | +33.3 |
| +32084 | +3.9 | +3.9 | +3.9 |
| +33318 | +29.5 | +29.4 | +29.4 |
| +34552 | -54.9 | -54.9 | -0.0 |
| +35786 | -29.5 | -29.4 | +25.5 |
| +37020 | -3.9 | -3.9 | -3.9 |
| +38254 | +21.6 | +21.6 | +21.6 |
| +39488 | +47.1 | +47.1 | -7.8 |
| +40722 | -37.3 | -37.3 | +17.7 |
| +41956 | -11.8 | -11.8 | -11.8 |
| +43190 | +13.8 | +13.7 | +13.7 |
| +44424 | +39.3 | +39.2 | +39.2 |
| +45658 | +64.8 | +64.7 | +9.8 |
| +46892 | -19.5 | -19.6 | +35.3 |
| +48126 | -104.0 | -104.0 | +5.9 |

In the second sweep, eight centres from 415.5 kHz below the first to
372 kHz above it, the carrier sat 106.8 to 107.0 Hz below its first
measure, where the older computation puts it at 106.9 Hz below.

Not measured: the owner's other computer, whose rtl-sdr 2.0.1 has the same
computation and the same `rtlsdr_set_direct_sampling`; another divider of
the tuner than 16; an RTL-SDR Blog V4.

### Spike 6, measured again (2026-11-17)

Measured again once pull requests 14a and 14b were merged, on the same
receiver, driver, carrier and settings as the first time, with Radiolack
at commit 719215c of `main`.

- **Calibrate's check names the driver.** Asked through the stream as the
  dialog asks it, with the driver's setting unknown, it answered the older
  computation, of rtl-sdr up to 2.0.1, in 9.4 s, and saved it; asked again
  it confirmed it, and again at 1.024 MS/s. With the setting known, the
  carrier read 109.9 Hz lower than with it unknown, the constant that the
  older computation leaves at the divider 16.
- **The spread is gone.** `tools/measure_pll.py` over 40 centre frequencies
  1.234 kHz apart, the grid off, then eight on the grid, 53 measures with
  those of the first centre: a spread of 0.2 Hz, where the first run found
  203 Hz, each measure within 0.1 Hz of the older computation's
  prediction, the crystal drifting by 0.5 Hz meanwhile. At 1.024 MS/s,
  over 16 centres and six on the grid: 0.1 Hz. Pull request 14's "done
  when", a spread under 10 Hz, holds.
- **The command order fix holds on the receiver.** Those predictions take
  the tuner's oscillator at the frequency asked plus the intermediate
  frequency of the sample rate, 1.815 MHz at 2.4 MS/s and 1.7 MHz at
  1.024 MS/s, no longer 3.57 MHz.

Not measured: another divider of the tuner, rtl-sdr 2.0.1 or 2.0.2, the
RTL-SDR Blog fork, an RTL-SDR Blog V4, and the check through a filter
narrower than 6 kHz.

### Spike 8 result (2026-11-17)

Measured with `tools/measure_listening.py` (later-milestones.md, section
2, pull request 1) on the owner's laptop: Intel Core i7-7500U at 2.70 GHz,
two cores and four logical processors, Python 3.11.2, NumPy 1.24.2. The
tool feeds the engine's own processing of a block (`engine._process_block`:
DC removal, display spectrum, detection, the VFO's channel, its meter and
its audio) with synthetic samples at 2.4 MS/s in the engine's blocks of
80000 samples, 30 a second: white noise at -40 dBFS, an AM station at
-30 dBFS 150 Hz off the VFO, modulated at 50% by a voice-like sound, whose
whole signal fades by up to 20 dB and whose carrier fades alone by up to
14 dB more, a steady carrier 1 kHz above it at -20 dB, which whistles in
its audio, and impulses of three samples at -6 dBFS every 10 ms. The VFO
is in AM with its 8 kHz filter, audio and detection on. Six
configurations process the same blocks, in an order that turns with each
block: without any tool, each tool alone and the four together, the tools
where the design puts them (`tools/listening.py`'s prototypes, through
subclasses of the demodulator in the tool; the engine's code is
unchanged). Each block's processor time is the processing thread's, not
the wall clock's; a run times 10 s of signal after 2 s that are not timed,
in which SAM locks and the notch finds the whistle; seven runs, each with
fresh state. In the timed runs SAM held its lock after 99% of the blocks,
the notch removed the whistle and the second line it makes on AM's
envelope, the blanker found impulses in every block and the fine spectrum
made ten frames a second.

- **The first version** of SAM and of the blanker were over their share,
  1.5% of one core each, and were reworked once. SAM's band-pass, a filter
  of 1441 taps through an FFT, became three moving averages in cascade by
  cumulative sums; the blanker's median of a whole block became the median
  of every 16th sample, and its search for impulses compares the samples'
  real and imaginary parts before computing any magnitude.
- **After the rework** SAM adds 1.0% and the blanker 1.4 to 1.5%; with the
  notch and the fine spectrum, 0.4% each, the four add 3.2 to 3.3%, well
  within the 6% they may add together.
- **The figures move with the computer's other work.** The laptop was
  busy with other work throughout. A first measure under heavier load
  (load average about 7 on four logical processors) gave a baseline of
  18.9% and, for the first version, 2.93% for SAM and 5.83% for the
  blanker; the tables below were measured one after the other under a load
  average of about 2, where the baseline took 12.5 to 13.9%, as in spike 4.
  Within a measure the runs spread by about half a percent for each tool.
- **Measured a third time** the same day, in a run of its own, with the
  laptop's desktop busier (load average 2 to 4): the baseline took 19.1%,
  SAM added 1.58% (0.86 to 2.06), the notch 0.78%, the blanker 2.39% (1.78
  to 2.70), the fine spectrum 0.53% and the four together 5.03% (4.34 to
  5.55). In proportion to the baseline the figures are those of the
  tables below: SAM adds a twelfth to the engine's processing, the
  blanker an eighth and the four together a quarter. What a tool costs in
  % of one core follows how fast the processor runs at the time; together
  the four stayed within their 6% in every measure, and SAM and the
  blanker, both reworked once, were over their 1.5% in this one.
- **By the rule fixed beforehand**, SAM, the notch and the fine spectrum
  are built as pull requests 2, 3 and 5 say: the notch and the fine
  spectrum within their share in every measure, SAM within it in two and
  just over it in the busier third, kept with that cost as the blanker is.
  The blanker, reworked once, measured 1.40% then 1.54%, at its share and
  once just over it: it is kept, with that cost, as the owner decided on
  2026-11-16. Its figure is the worst case, an impulse in every block; a
  block without one costs less, since it is not copied.

Added to the baseline, in % of one core, the median of seven runs with the
lowest and the highest:

| Tool | First version | After its rework, first measure | After its rework, second measure |
| --- | --- | --- | --- |
| Baseline, the engine alone | 13.90 (11.10 to 18.10) | 12.54 (11.53 to 13.25) | 12.71 (11.53 to 13.61) |
| Synchronous AM | 2.14 (1.48 to 3.45) | 1.00 (0.90 to 1.28) | 1.01 (0.91 to 1.38) |
| Automatic notch | 0.46 (-0.04 to 1.24) | 0.43 (0.29 to 0.69) | 0.37 (0.32 to 0.62) |
| Noise blanker | 4.60 (3.50 to 5.95) | 1.40 (1.22 to 1.81) | 1.54 (1.24 to 2.05) |
| Fine spectrum | 0.52 (0.25 to 0.66) | 0.36 (0.19 to 0.46) | 0.42 (0.16 to 0.51) |
| The four together | 7.90 (6.08 to 10.24) | 3.16 (2.95 to 3.69) | 3.27 (2.92 to 3.58) |

The baseline's row is its own cost, not an addition. The notch's taps,
computed again when a notch comes, goes or moves, take 1.6 to 1.9 ms each
time, outside these figures. What the prototypes showed about the design,
and the choices made, are in later-milestones.md, section 2.

These shares of one core were measured back to back, the blocks processed
one after the other: they are shares of the work, as spike 7 found
(2026-11-18, Back to back and paced). At a receiver's pace, on a processor
that slows down between blocks, each tool weighs as the engine's own
processing does, in proportion (not measured paced): there the engine
takes a third to 45% of one core at every rate on the owner's laptop,
against 9 to 14% back to back at 2.4 MS/s, and a tool its share of that,
about a twelfth more for SAM and an eighth for the blanker. The figures
and the decision above are unchanged.

Not measured: the engine in other modes than AM (the notch costs the same
in SSB; the fine spectrum alone took 0.7% at WFM's 320 kHz channel against
0.2% at 48 kHz), other sample rates, NumPy 2, another computer, and the
tools on a receiver's signals.

### Spike 7 result (2026-11-18)

The first pull request of Any receiver (later-milestones.md, section 1)
asks three questions. The first two are answered on the owner's laptop;
the third, on the owner's word, with the owner's V3 on the same laptop
(below), and on the way it showed that a share of one core measured back
to back is not what a user sees (below, Back to back and paced).

**Which sample rates the engine holds.** Measured with
`tools/measure_rates.py` on the owner's laptop: Intel Core i7-7500U at
2.70 GHz, two cores and four logical processors, Python 3.11.2, NumPy
1.24.2. The tool feeds the engine's own processing of a block
(`engine._process_block`: DC removal, display spectrum, detection, the
VFO's channel, its meter and its audio) with synthetic samples at 2.4,
3.2, 4, 5, 6, 8 and 10 MS/s, in the block that the engine takes at each
rate: white noise at -40 dBFS, an NFM station at -30 dBFS 300 kHz from
the centre, its 1 kHz tone at 2.5 kHz of deviation, and three steady
carriers within 1.2 MHz of the centre; the VFO on the station in NFM with
its 10 kHz filter, audio and detection on. It times as well what bringing
the samples in costs a SoapySDR source, which the rule's 50% includes:
each block in CS8, CS16 and CF32, copied out in reads of 16384 samples as
`readStream` hands them, kept in a buffer of half a second that drops the
oldest (`NativeBuffer`, as the rtl_tcp client's), then taken and converted
to complex64. Every rate and every format processes its blocks in an
order that turns with each block; each block's processor time is the
processing thread's; a run times 5 s of signal at each rate after 1 s not
timed; seven runs, each with fresh state. The squelch was open after
every block and detection searched three times a second at every rate.

- **Nothing in the engine changes with the rate.** The engine already
  takes the rate over 30 as its block (`Engine.run`), 80000 samples at
  2.4 MS/s, 266667 at 8 and 333333 at 10, 30 frames a second. The display
  keeps its four FFTs of 8192 samples a frame: they read 41% of a block's
  samples at 2.4 MS/s and 12% at 8, and a bin grows from 293 Hz to 977 Hz
  at 8 MS/s. Their cost stays the same; what grows with the rate is the
  demodulator's front filter, whose transition stays 8 kHz whatever the
  rate, so that its taps grow with it: it filters 1300 samples of overlap
  in segments of 6400 at 2.4 MS/s, 5625 in segments of 20000 at 10 MS/s,
  where its FFTs take most of a block's time.
- **The intake** takes 0.7 to 1.0% of one core at 2.4 MS/s, 2.5 to 5.8% at
  8 MS/s and 3.4 to 7.2% at 10 MS/s, CS8 the least and CF32, four times
  CS8's bytes, the most.
- **By the rule fixed beforehand**, a rate above 3.2 MS/s is offered when
  the engine and the intake together stay under 50% of one core: 4, 5, 6
  and 8 MS/s are, 8 MS/s at 32.8 to 37.5% by the format and the measure,
  and 46.3% in the busiest run; 10 MS/s is not, 48.0 to 54.3%, on the
  limit (below), and up to 66.6% in the busiest run. 6 MS/s cost no more
  than 5 MS/s.
- **What it means for the devices.** A rate between two that were measured
  costs no more than the higher one, the cost growing with the rate: a
  device's rates up to 8 MS/s are offered, those above are not. The
  RSPdx-R2's, from 62.5 kHz to 10 MS/s in SoapySDRPlay3's list (to
  10.66 MS/s as read on the device on 2026-12-04), are offered up to
  8 MS/s: those above are not. The HackRF One's, 2 to
  20 MS/s, are offered from 2 to 8 MS/s: the 10 to 20 MS/s that it can give
  are not, and its documentation advises 8 MS/s or more against aliases
  (to be read again in pull request 2), which leaves 8 MS/s as its rate.

The engine and the intake, in % of one core, the median of seven runs with
the lowest and the highest; load average 2.4 at the start, 2.1 to 3.6 at
the runs' ends:

| MS/s | Block (samples) | Display bin (Hz) | Engine | Intake CS8 | Intake CS16 | Intake CF32 | Total CS8 | Total CS16 | Total CF32 | Rule |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2.4 | 80000 | 293 | 12.9 (12.2 to 15.5) | 0.7 (0.6 to 0.9) | 0.8 (0.7 to 1.2) | 1.0 (0.8 to 1.4) | 13.5 (12.7 to 16.4) | 13.6 (12.8 to 16.7) | 13.9 (13.0 to 16.9) | offered (up to 3.2 MS/s) |
| 3.2 | 106667 | 391 | 15.7 (15.0 to 19.2) | 0.9 (0.9 to 1.3) | 1.2 (1.1 to 1.7) | 1.7 (1.4 to 2.3) | 16.6 (15.9 to 20.4) | 16.9 (16.0 to 20.9) | 17.4 (16.5 to 21.5) | offered (up to 3.2 MS/s) |
| 4 | 133333 | 488 | 19.0 (17.9 to 22.6) | 1.2 (1.1 to 1.5) | 1.6 (1.4 to 2.0) | 2.8 (2.2 to 3.2) | 20.2 (19.0 to 24.1) | 20.6 (19.3 to 24.6) | 21.9 (20.1 to 25.8) | offered |
| 5 | 166667 | 610 | 23.4 (22.1 to 27.7) | 1.6 (1.4 to 1.9) | 2.1 (1.9 to 2.6) | 3.6 (3.1 to 4.3) | 24.9 (23.5 to 29.6) | 25.8 (24.0 to 30.3) | 27.0 (25.2 to 32.0) | offered |
| 6 | 200000 | 732 | 23.4 (22.9 to 30.1) | 1.8 (1.7 to 2.2) | 2.6 (2.3 to 3.5) | 4.1 (3.6 to 5.2) | 25.2 (24.6 to 32.3) | 26.1 (25.2 to 33.5) | 27.5 (26.5 to 35.2) | offered |
| 8 | 266667 | 977 | 31.8 (30.3 to 39.2) | 2.5 (2.3 to 3.2) | 4.1 (3.5 to 4.9) | 5.8 (5.1 to 7.1) | 34.3 (32.6 to 42.3) | 35.9 (33.8 to 44.1) | 37.5 (35.4 to 46.3) | offered |
| 10 | 333333 | 1221 | 47.1 (45.5 to 58.4) | 3.4 (3.1 to 4.0) | 5.0 (4.6 to 5.8) | 7.2 (6.9 to 8.2) | 50.3 (48.6 to 62.4) | 52.0 (50.2 to 64.3) | 54.3 (52.5 to 66.6) | not offered |

Measured a second time right after, the load average 1.4 to 2.5, the
laptop less busy:

| MS/s | Engine | Intake CS8 | Intake CS16 | Intake CF32 | Total CS8 | Total CS16 | Total CF32 | Rule |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2.4 | 11.8 (11.5 to 12.9) | 0.6 (0.6 to 0.7) | 0.7 (0.7 to 0.8) | 0.9 (0.8 to 1.0) | 12.4 (12.0 to 13.6) | 12.6 (12.2 to 13.7) | 12.7 (12.3 to 13.9) | offered (up to 3.2 MS/s) |
| 3.2 | 14.7 (14.3 to 15.8) | 0.9 (0.8 to 1.0) | 1.0 (1.0 to 1.2) | 1.5 (1.3 to 1.7) | 15.5 (15.2 to 16.7) | 15.6 (15.3 to 16.8) | 16.1 (15.8 to 17.3) | offered (up to 3.2 MS/s) |
| 4 | 18.0 (17.7 to 19.1) | 1.2 (1.1 to 1.3) | 1.4 (1.4 to 1.6) | 2.7 (2.5 to 3.0) | 19.1 (18.8 to 20.4) | 19.4 (19.1 to 20.7) | 20.6 (20.4 to 22.2) | offered |
| 5 | 22.5 (21.6 to 24.4) | 1.5 (1.3 to 1.6) | 2.0 (1.8 to 2.3) | 3.3 (3.2 to 3.9) | 23.9 (22.9 to 26.0) | 24.4 (23.3 to 26.7) | 25.8 (24.7 to 28.4) | offered |
| 6 | 22.2 (21.7 to 24.0) | 1.7 (1.6 to 2.0) | 2.3 (2.3 to 2.6) | 3.9 (3.6 to 4.4) | 23.8 (23.4 to 26.0) | 24.5 (24.0 to 26.6) | 26.0 (25.5 to 28.4) | offered |
| 8 | 30.4 (29.0 to 32.0) | 2.4 (2.2 to 2.6) | 3.8 (3.5 to 4.3) | 5.7 (5.1 to 6.1) | 32.8 (31.3 to 34.6) | 34.3 (32.7 to 36.3) | 36.1 (34.3 to 38.1) | offered |
| 10 | 44.8 (44.2 to 48.2) | 3.0 (2.9 to 3.5) | 4.6 (4.4 to 5.4) | 6.9 (6.5 to 7.4) | 48.0 (47.1 to 51.6) | 49.4 (48.6 to 53.4) | 51.8 (50.7 to 55.5) | the tool: offered in CS8 and CS16 |

10 MS/s lies on the limit: under 50% in CS8 and CS16 in the second
measure, by 2.0 and 0.6 points of one core, over it in CF32, over it in
every format in the first measure, and over it in single runs of both. It
is not offered: a rate is offered when it stays under 50%, which 10 MS/s
does not do from one measure, or one run, to the next on this laptop; the
measure leaves out work that grows with the rate (the noise blanker, which
reads every sample: 1.4% of one core at 2.4 MS/s in spike 8, about 6% at
10 MS/s) and the rest of Radiolack's work (the event loop, the frames for
the interfaces, the reading thread's wait). 8 MS/s stayed under 47% in
every run of both measures.

**Whether a search by driver stays off the network.** Read first in the
code, then measured with `tools/check_search.py` on the owner's laptop,
Debian 12, SoapySDR 0.8.1 and Debian's modules: airspy 0.2.0, bladerf
0.4.1, hackrf 0.3.3, lms7 (LimeSuite 22.09.1, driver `lime`), remote 0.5.2,
and audio, miri, osmosdr, redpitaya, rfspace, rtlsdr and uhd; no receiver
of the drivers searched plugged in.

- **The code.** SoapySDR 0.8.1's `Device::enumerate` (lib/Factory.cpp)
  loads every installed module at its first call, then runs the search of
  the driver that the `driver` argument names, and that one alone, in the
  calling thread; without a `driver` it runs every module's search, each
  in a thread of its own. SoapyRemote 0.5.2's search (client/
  Registration.cpp, DiscoverServers.cpp) runs, without a `remote`
  argument, two discoveries: mDNS through avahi-daemon, which it asks
  over D-Bus, and SSDP, which it sends itself.
- **A network namespace is not enough.** The system bus is a Unix socket on
  the file system, which a network namespace does not hide: from
  `unshare -rn`, a search without a driver would still have avahi-daemon,
  outside the namespace, search the owner's network. The tool therefore
  adds a trap: a library preloaded into the search's process installs a
  seccomp filter that refuses every `socket()` system call but netlink's,
  in every thread, whichever library makes it, and reports its family and
  type; the same library replaces librtlsdr's listing and opening, which
  find no receiver. Every way to the network, or to a daemon that would
  reach it, starts with a socket. A check of the trap runs first: a socket
  of the internet family and one of the Unix family refused and reported,
  and librtlsdr's listing replaced.
- **What the searches did.** Each in a process of its own, as Radiolack
  will call it, `SoapySDR.Device.enumerate({"driver": DRIVER})`:

  | Driver | Devices found | Sockets tried | librtlsdr calls | Verdict |
  | --- | --- | --- | --- | --- |
  | hackrf | 0 | none | none | stays off the network |
  | airspy | 0 | none | none | stays off the network |
  | airspyhf | 0 | none | none | no module installed here registers it: nothing searched |
  | lime | 0 | none | none | stays off the network |
  | bladerf | 0 | none | none | stays off the network |
  | sdrplay | 0 | none | none | no module installed here registers it: nothing searched |
  | remote, the control | 0 | unix stream, unix stream, inet6 stream | none | tried to make a socket |

  A search for a driver that no module registers loaded every module and
  made no socket: loading the modules makes none. The control, the one
  search that reaches for the network, was caught at its first sockets and
  refused: two of the Unix family, as avahi's client opens to reach
  D-Bus, and one of the internet's.
- **By the rule fixed beforehand**, no driver measured leaves the list:
  `hackrf`, `airspy`, `lime` and `bladerf` stay. `airspyhf`, whose module
  is not installed here, stays by its code: SoapyAirspyHF's search calls
  libairspyhf's `airspyhf_list_devices`, libusb's listing of the USB
  devices, which opens only those with the Airspy HF+'s identifiers to read
  their serial number. `sdrplay` is undecided: SoapySDRPlay3's search
  goes through SDRplay's closed API, which speaks to SDRplay's service on
  the same computer, and its code cannot tell how. It is decided by
  `python3 tools/check_search.py sdrplay` once the owner has installed
  SDRplay's API and module for the RSPdx-R2, before pull request 3 lists
  it; a Unix socket to SDRplay's service there is not the network, which
  the rule is about, and the planning session reads what the tool reports.
- **`sdrplay`, decided on 2026-12-04**, with SDRplay's API 3.15.2 and
  SoapySDRPlay3 installed on the owner's laptop and the RSPdx-R2 plugged
  in: its search found the device and made two Unix datagram sockets,
  which the trap refused, and nothing else. They were the API library's
  messages to the system log (`__syslog_chk`, through `/dev/log`), not
  SDRplay's service and not the network: the trap now replaces the C
  library's system log functions, writing the messages on the error
  output, counted, and the search then gives

  | Driver | Devices found | Sockets tried | librtlsdr calls | System log messages | Verdict |
  | --- | --- | --- | --- | --- | --- |
  | sdrplay | 1 | none | none | 2 | stays off the network |

  the two messages saying that the API opened and closed. By the rule,
  `sdrplay` joins the list, last. The search talks to SDRplay's service,
  which reaches the network by itself to register the receiver unless the
  user blocks it (README.md, Installation).

Limits of the method: the trap sees the `socket()` system calls of the
search's process on x86-64; it would miss a socket that the process did
not make (one inherited, or opened through io_uring), and it sees what
the modules do without a device plugged in, not what a module does once
it finds one. The files and USB devices that a search reads are not
traced; librtlsdr's replacement keeps an RTL-SDR out of any search.

**Whether a Python thread reads 2.4 MS/s without losing samples.**
Measured on the owner's word, on the owner's RTL-SDR Blog V3 through
SoapySDR's rtlsdr module 0.3.3 (`driver=rtlsdr`), with `main` at 5544f03
and nothing else using the receiver (Radiolack and rtl_tcp stopped).
`tools/measure_reader.py` opens the receiver through SoapySDR, reads it
from a thread into a `NativeBuffer` for a minute, while this thread takes
the engine's blocks, converts and processes them as the engine does, and
reports the samples received against those the device's timestamps span
and those the wall clock expects, the overflows the device reported, the
gaps, the time-outs and stream errors, the samples dropped for the engine,
and both threads' processor time. Its tests run it against
`tests/soapysdr/SoapySDR.py`, a stand-in for the module. The planning
session ran:

```
python3 tools/measure_reader.py driver=rtlsdr --rate 2.4 --frequency 145 --seconds 60 --output reader.md
python3 tools/measure_reader.py driver=rtlsdr --rate 2.4 --frequency 145 --seconds 60 --without-engine
```

| Measure | With the engine's processing | Blocks taken, not processed |
| --- | --- | --- |
| Reading | 60.1 s, 2.4 MS/s, native format CS8, reads of up to 131072 samples (the stream's MTU) | the same |
| Samples received | 144179200 | 144179200 |
| Samples the wall clock expects since the first came | 144180680 (0.00% short) | 144182455 (0.00% short) |
| Overflows the device reported | 0 | 0 |
| Reads | 1100, 0 timed out | 1100, 0 timed out |
| Stream errors | none | none |
| Samples the buffer dropped, the engine behind | 0 | 0 |
| The engine's blocks | 1799, no wait of 0.5 s without one | 1799, no wait of 0.5 s without one |
| Reading thread, % of one core | 1.24 | 2.50 |
| Engine's thread, % of one core | 36.02 | 2.15 |
| Load average at start, over a minute | 2.75 | 1.79 |

- **No sample was lost.** Every read gave a whole MTU, 1100 reads in
  60.1 s, as many samples as the wall clock expects within 1480 and 3255
  samples, under a millisecond; the device reported no overflow, no read
  timed out or failed, and the buffer dropped nothing for the engine.
- **The tool's verdict said the opposite**, "Samples were lost", and was
  wrong: the rtlsdr module's timestamps advance by exactly twice the
  samples read, at every read, as they count the I and Q bytes. The tool
  read them as samples and found 1099 "gaps" for 1100 reads, a span of
  288227328 samples for 144179200 received (1099 reads of 262144 and the
  last one's 131072). It now tells timestamps that run at a constant
  multiple of the samples read from those that count them, says so and
  leaves the former out; the verdict then rests on the overflows, the
  reads that failed, the samples dropped and the wall clock, with an
  allowance of 0.1% and two reads of the MTU for the clock's first and
  last readings (the tool's docstring gives the rule). Its tests feed the
  stand-in the same pattern, 1100 reads of 131072 samples, each timestamp
  a read ahead, and it says that no sample was lost.
- **By the rule fixed beforehand**, the reader stays a thread in the
  engine's process, and pull request 2 builds the source that way.
- The engine's thread took 36% of one core, where `tools/measure_rates.py`
  gives 12% at 2.4 MS/s back to back: the pace, as the next part shows.
  The reading thread took 1.24% with the engine's processing beside it and
  2.50% without, for the same reads: likely the same cause, the processor
  idling more, and slower, without the engine's work; not measured.

Read from the binding's code, two points bear on the reading thread:
SoapySDR 0.8.1's Python module is built with SWIG's `-threads`
(python/CMakeLists.txt), so `readStream` releases Python's lock while it
waits for samples; and `getNativeStreamFormat` takes the full scale as a
C++ reference that the binding gives Python no way to pass. The tool tries
the call, then takes the first of the formats the device lists among CS8,
CS16 and CF32, which its report names: the modules of the RTL-SDR, the
HackRF and SDRplay list their native format first (CS8, CS8 and CS16, read
in their code).

**Back to back and paced.** The engine's 36% of one core in the reading
measure, against 12% from `tools/measure_rates.py`, led the planning
session further, the same day on the same laptop:

- Radiolack itself, on the V3 through rtl_tcp at 2.4 MS/s, one interface
  listening with audio and detection, took 36.6% of one core, all its
  threads, and rtl_tcp 0.9%: the reading measure's figure.
- Not the samples: two seconds of the receiver's samples held in memory
  and processed back to back took 9.0% of one core, synthetic noise of the
  same level 9.2%.
- The pace: the same 60 blocks took 14% of one core per second of signal
  back to back, and 40% processed one every 33 ms, as a receiver delivers
  them. The laptop's processor (intel_pstate, its governor powersave, 400
  MHz to 3.5 GHz, on mains) slows down between blocks, and each block then
  takes longer.

Paced, every rate costs about the same share of one core, and what grows
with the rate is the time a block takes (the planning session's measure,
69 blocks at each rate):

| MS/s | Back to back | Paced | Longest block | Blocks over 33 ms |
| --- | --- | --- | --- | --- |
| 2.4 | 9.0% | 40.1% | 22.6 ms | 0 of 69 |
| 3.2 | 11.4% | 33.8% | 27.4 ms | 0 of 69 |
| 5 | 17.7% | 42.3% | 20.3 ms | 0 of 69 |
| 8 | 25.1% | 41.1% | 36.6 ms | 3 of 69 |
| 10 | 31.6% | 40.3% | 37.3 ms | 3 of 69 |

`tools/measure_rates.py` now measures both: back to back, as before, then
paced, each rate's blocks processed one every period (the block over the
rate, 1/30 s), reporting the processor time per second of signal, the
mean and the longest time a block took against its period, and how many
ran over it. Run on the same laptop with its defaults the same day, five
runs of 5 s at each rate after 1 s not timed, load average 1.1 at the
start, 0.9 to 2.3 at the measures' ends (the engine's share of one core:
the median of the runs, the lowest and the highest; the mean and the
longest block, and the blocks over the period, over every run):

| MS/s | Back to back | Paced | Mean block | Longest block | Blocks over 33.3 ms |
| --- | --- | --- | --- | --- | --- |
| 2.4 | 11.3% (10.5 to 12.2) | 33.7% (21.3 to 36.2) | 10.3 ms | 28.1 ms | 0 of 750 |
| 3.2 | 14.4% (13.2 to 15.1) | 32.4% (22.9 to 42.9) | 11.1 ms | 37.0 ms | 1 of 750 |
| 4 | 18.0% (16.7 to 18.8) | 33.2% (30.7 to 40.8) | 11.5 ms | 37.7 ms | 3 of 750 |
| 5 | 21.4% (20.3 to 22.8) | 39.5% (34.4 to 44.3) | 13.2 ms | 46.2 ms | 2 of 750 |
| 6 | 21.6% (20.2 to 23.0) | 38.5% (36.7 to 42.1) | 13.0 ms | 41.7 ms | 3 of 750 |
| 8 | 28.9% (27.0 to 30.5) | 40.0% (36.6 to 44.0) | 13.6 ms | 42.0 ms | 7 of 750 |
| 10 | 42.8% (41.1 to 46.4) | 43.1% (40.1 to 45.4) | 14.6 ms | 54.4 ms | 10 of 750 |

The same picture, with differences that come from run to run: paced, the
share of one core stays between about a third and 45% at every rate,
spread more widely at the low rates (21 to 36% at 2.4 MS/s from one run
to the next), and a block runs over its period now and then at every rate
from 3.2 MS/s, one in a hundred at 10 MS/s, 54 ms at most, while the mean
block stays under half its period. Back to back, this measure gave the
lowest figures of the three: 10 MS/s, with the intake, came to 45.6 to 49.3%
by the format, under 50% in every format's median, which the tool's table
marks offered; single runs went to 53.2%. As decided above, 10 MS/s is
not offered: it does not stay under 50% from one measure, or one run, to
the next.

- **What each measure tells.** Back to back is the work to do, the
  processor kept busy: it stays the rule's measure, and the decision above
  stands, rates up to 8 MS/s offered and 10 MS/s not. Paced is what a
  system monitor shows while Radiolack runs, on a processor that slows
  down between blocks, and whether a block fits its period on this
  computer. A share of one core read while Radiolack runs therefore says
  little of the work on such a computer, and the shares measured back to
  back here and in spike 8 are shares of the work.
- **8 MS/s is to confirm on a receiver at that rate**, the RSPdx-R2: paced,
  a few blocks took longer than the 33 ms they have, 3 of 69 at 8 and
  10 MS/s in the planning session's measure, 7 and 10 of 750 in the
  tool's, and now and then at the lower rates from 3.2 MS/s, which the
  buffer, half a second, absorbs while the mean stays well under.
  Confirmed on 2026-12-04: `tools/measure_reader.py driver=sdrplay --rate
  8` read the RSPdx-R2 for 60 s, in CS16, without losing a sample, no
  overflow from the device and no block dropped by the buffer, the reading
  thread at 2.2% of one core and the engine's processing at 32%, the
  laptop otherwise busy (load average 4 to 6).
- **What pull request 2 reports when its source runs**: the blocks that
  took longer than their period and the samples the buffer dropped, an
  engine or a reader behind, with the device's overflows (logged at most
  once a minute, with their count), so that a rate that a computer does
  not hold shows on that computer.

Not measured: the listening tools above 2.4 MS/s (the blanker works on
every sample, SAM, the notch and the fine spectrum at the channel's rate),
the WFM channel above 2.4 MS/s, the drivers' own threads (libusb's
transfers), NumPy 2, another computer, the searches with a device plugged
in, `airspyhf` and `sdrplay` searched; the reading thread with another
device than the V3, another module's timestamps, a rate above 2.4 MS/s
from a real device, or for longer than a minute; and a paced block's time
on another governor or computer. Since measured, on 2026-12-04: `sdrplay`
searched with a device plugged in, and the reading thread on the RSPdx-R2
at 8 MS/s for a minute.

### Spike 9 result (2026-11-22)

Measured with `tools/measure_radios.py` (later-milestones.md, section 5,
pull request 1) before the engine is split into radios: two radios are
two engines in one process, on one event loop, as the radios will be. Each
reads an rtl_tcp source at 2.4 MS/s from a stand-in for rtl_tcp in a
process of its own, which sends a synthetic scene on the wall clock, keeps
its VFO in NFM on the scene's station with detection on, and has a
listener: an interface's stream over the WebSocket that takes its spectrum
frames and plays its audio as the AudioWorklet does, starting once 150 ms
are buffered. Ten minutes after 5 s that are not counted; Radiolack's
processor time read from /proc every second, the rule fixed beforehand:
no listener's audio runs dry and every 10 s window stays under 120% of one
core, 60% of two.

| Computer, radios | Mean, % of one core | 10 s windows, lowest to highest | Ran dry | Least buffered (ms) | Longest between frames (ms) | Rule |
| --- | --- | --- | --- | --- | --- | --- |
| Computer next to the receivers, 2 in one process | 57.8 | 27.3 to 62.3 | 0, 0 | 121, 120 | 48, 47 | passed |
| Computer next to the receivers, 4 in one process | 104.1 | 74.2 to 138.2 | 0 each | 96 to 108 | 49 to 55 | failed (processor) |
| Owner's laptop, 2 in one process, first | 85.6 | 59.0 to 116.6 | 0, 0 | 20, 14 | 147, 154 | passed |
| Owner's laptop, 2 in one process, second | 91.5 | 68.6 to 114.8 | 1, 1 | 23, 17 | 145, 149 | failed (audio) |
| Owner's laptop, 2 in one process, third | 113.2 | 90.3 to 127.3 | 1, 0 | 0, 36 | 131, 128 | failed (both) |
| Owner's laptop, 1 radio | 45.4 | 42.3 to 47.3 | 0 | 59 | 83 | passed |
| Owner's laptop, 2 in a process each, at once | 28.5 + 27.9 | 26.1 to 30.5, 25.4 to 29.7 | 0, 0 | 90, 88 | 79, 82 | passed |

The computer next to the receivers has an Intel Core i7-1280P, 20 logical
processors; the owner's laptop an i7-7500U, two cores and four logical
processors, busy throughout with its desktop and other programs, a load
average of 1.0 to 3.5. The first runs Python 3.14.4, NumPy 2.3.5 and
aiohttp 3.13.3, the laptop Python 3.11.2, NumPy 1.24.2 and aiohttp 3.8.4,
both with the powersave governor. Radiolack logged no warning, refused no
command, and no receiver fell behind in any measure.

- **Where the radios run, they pass.** On the computer next to the
  receivers, the one the design's "Done when" names, two radios take 29%
  of two cores and the audio never comes near running dry: 120 ms
  buffered at the least, frames at most 48 ms apart.
- **On the owner's laptop, two radios in one process are at the limit.**
  With one radio, frames come at most 83 ms apart; with two in one
  process, 128 to 154 ms, against the 150 ms the interface buffers: in two
  measures of three, a listener ran dry once in ten minutes, 20 ms short
  in the one measure that timed it, 74 s into it. The measuring process,
  which plays the listeners, paused 25 ms at most then: the frames came
  late from Radiolack. The third measure also went over the processor's
  limit in one 10 s window, 127% of one core.
- **What a process per radio changes.** Two Radiolacks of one radio each,
  run at once on the laptop, kept the frames as close as one radio alone,
  82 ms apart at most, 88 ms buffered at the least, and took 56% of one
  core together, half what two radios took in one process. The frames'
  gaps point at the two radios' Python work taking turns under one
  interpreter lock; the processor's share also moves with its frequency,
  which the powersave governor raises with the load, so the half is not
  a measure of the work alone (spike 7). In practice, a process per radio
  means the radios in child processes, the engine in the parent relaying
  their frames, audio and states, and the radios reaching what they share
  (bookmarks, band plan, observations, kept scans, the store) through
  messages: pull request 3 grows by that layer, and each radio adds a
  Python interpreter with NumPy and Radiolack's modules, 56 MB before it
  reads a sample.
- **Four radios** in one process keep their audio on the computer next to
  the receivers but go over the processor's limit, 52% of two cores on
  average and 69% at the highest.

Decided on 2026-11-22 by the owner: a process per radio (Decisions);
its design keeps the first radio in Radiolack's process.

Not measured: the radios once split (the measure runs engines), the native
window's own work on the laptop, another listener than the tool's model of
the AudioWorklet, three radios, and a process per radio on the computer
next to the receivers.

### Spike 10 result (2026-12-09)

Answered with a throwaway prototype, kept out of the repository, on the
owner's recordings and on public KiwiSDRs' I/Q
([`later-milestones.md`](later-milestones.md), section 6, Where the spike
stands). AAC decodes through Debian's `libfaad2`, in `main` on the four
supported systems; xHE-AAC only through FFmpeg 7.1 or later, which Debian
12 and Ubuntu 24.04 lack, and no xHE-AAC broadcast was recorded. Two
broadcasters that the owner recorded, robustness mode B at 10 kHz, in
16-QAM and 64-QAM, decode to audio in about 5% of one core on the owner's
laptop, the Viterbi decoder compiled, the only loop that needs it; in
NumPy alone the chain takes about 55%. At the owner's place, 64-QAM sits
at its threshold, about 13 dB, and plays with dropouts. The channel
decoder is written for Radiolack, with Dream as the reference for the
standard's conventions. The milestone goes on; the owner's decisions are
in the decisions above, on 2026-12-09.

### Spike 11 result (2026-12-03)

Measured with `tools/measure_plugins.py` ([`plugins.md`](plugins.md),
Pull requests, 3) on ADS-B's decoding core, `radiolack/plugins/mode_s.py`,
which the engine does not use yet, and the modulator written for its
tests, `tests/mode_s_modulator.py`. The owner chose to run the spike the
day the plugins were designed, before DRM's milestone ends.

The scene is a busy sky of 1,000 frames a second on average, arriving at
random and overlapping as they come: extended squitters (DF 17, 45%, and
DF 18, 5%), acquisition squitters (DF 11, 25%) and surveillance replies
(DF 4, 5, 20 and 21, 25%), which the decoder sets aside, from 200
fictitious aircraft, at 6, 9, 12, 15, 20 and 30 dB over the noise in
equal shares (the pulses' power over the noise's within the sample rate),
their carriers' phases drawn at random and their frequencies within
200 kHz of the receiver's. Each sample is the signal averaged over its
time, as a receiver whose band is its sample rate gives it. The decoder
takes the scene in the engine's blocks, 30 a second, correcting one bit
within its limits: five runs of 10 s at each rate after 1 s not timed,
seeds 1 to 5, back to back and then paced, a block every 1/30 s. A frame
counts as found when one returned carries its bytes and starts within
1 µs of it. The rules were fixed beforehand (plugins.md, Spike, first
pull request).

The processor time of the decoding thread, in % of one core (the median of
the runs, then the lowest and the highest), and, paced, the blocks' mean
and longest time and those over their 33 ms, of 1,500 at each rate:

| Computer | MS/s | Back to back | Paced | Paced block, mean / longest | Over 33 ms |
| --- | --- | --- | --- | --- | --- |
| Owner's laptop | 2 | 7.0 (6.9 to 7.1) | 30.0 (28.3 to 32.8) | 10.2 / 26.1 ms | 0 |
| Owner's laptop | 2.4 | 8.2 (8.0 to 8.5) | 34.6 (32.3 to 41.7) | 11.9 / 28.8 ms | 0 |
| Owner's laptop | 3.2 | 9.9 (9.7 to 10.0) | 29.0 (25.7 to 29.8) | 9.4 / 34.1 ms | 1 |
| Computer next to the receivers | 2 | 4.1 (3.9 to 7.7) | 17.1 (7.3 to 18.2) | 4.6 / 8.8 ms | 0 |
| Computer next to the receivers | 2.4 | 6.0 (4.8 to 9.6) | 18.0 (13.9 to 20.7) | 6.1 / 9.7 ms | 0 |
| Computer next to the receivers | 3.2 | 7.8 (5.8 to 38.2) | 13.3 (13.0 to 16.8) | 4.7 / 10.0 ms | 0 |

The owner's laptop has an Intel Core i7-7500U, four logical processors,
and ran Python 3.13.5 and NumPy 2.2.4, a load average of about 1; the
computer next to the receivers an Intel Core i7-1280P, 20 logical
processors, Python 3.14.4 and NumPy 2.3.5, with its Radiolack service
running, a load average of 1 to 5, which reached 5 in the run that took
38.2% at 3.2 MS/s. Both run the powersave governor.

The frames alone in the air, about 5,600 at each level, found without
correction, then with one bit corrected; both computers found the same
frames:

| MS/s | 6 dB | 9 dB | 12 dB | 15 dB | 20 dB | 30 dB |
| --- | --- | --- | --- | --- | --- | --- |
| 2 | 0.1, 0.1% | 6.9, 10.1% | 41.0, 46.6% | 65.6, 69.2% | 81.9, 83.1% | 90.9, 91.2% |
| 2.4 | 0.0, 0.0% | 4.5, 6.4% | 69.2, 83.0% | 98.7, 99.2% | 100, 100% | 100, 100% |
| 3.2 | 0.2, 0.2% | 43.2, 59.2% | 98.3, 99.3% | 100, 100% | 100, 100% | 100, 100% |

Of the frames that another overlaps, about 1,270 at each level, the
decoder finds few: at 2.4 MS/s, 6.6% at 12 dB, 44.2% at 20 dB and 81.9%
at 30 dB, corrected ones included.

- **Rule 3 passes.** None of the 70,189 frames returned over the three
  rates carried content that was not sent, the 2,900 corrected included,
  and none came twice.
- **Rule 2 fails at 2.4 MS/s.** 69.2% of the frames 12 dB over the noise
  are found, 83.0% with one bit corrected, against 95%; 98.7% from 15 dB.
  The rule allowed two reworks within the spike, and both were made: the
  second reading of the bits, with their neighbours' pulses and the
  frame's amplitude (48% at 12 dB before it), then the placement to a
  tenth of a sample and the correction. The frames lost at 12 dB are lost
  in their bits, not in the search: in a scene of its own, 99.6% of them
  passed the thresholds and had their bits read. At 2.4 MS/s a half bit
  spans 1.2 samples and shares its edge samples with its neighbours: told
  each frame's exact start and amplitude and every neighbouring bit's
  true value, the same reading of the magnitudes found 76% of 400
  extended squitters at 12 dB, in a measure of its own. 95% at 12 dB is
  out of reach at 2.4 MS/s for a decoder that reads the magnitudes; at
  3.2 MS/s, 98.3% are found, 99.3% with the correction.
- **2 MS/s is out.** Two samples a bit leave a frame's place ambiguous:
  41.0% of the frames are found at 12 dB, and 90.9% even at 30 dB. The
  fallback of rule 1, measuring again at 2 MS/s, leaves nothing to fall
  back on.
- **Rule 1, as written, fails on the laptop; the work passes on both.**
  Paced at 2.4 MS/s, the laptop showed 34.6% of one core, over the 20%,
  and the computer next to the receivers 18.0%, within it, with two runs
  over it, 20.5 and 20.7%. Back to back, the work, the decoder takes 8.2
  and 6.0%. The paced figure is mostly the processor slowing down between
  blocks, as spike 7 found for the engine: on the laptop, the decoder held
  to one core and paced at 2.4 MS/s took 31.0% of one core, and 8.5%
  while a busy loop on its other core kept the processor at speed, its
  blocks taking 10.5 ms, then 2.9 ms, on average (two runs of 5 s each).
  Spike 7 decided that back to back measures the work, and that paced
  tells whether a block fits its period: the rule's "paced" went against
  that decision. Every paced block fitted its 33 ms but one, 34.1 ms, at
  3.2 MS/s on the laptop.

Decided on 2026-12-04 by the owner, on these four proposals:

1. Rule 1 reads the work, back to back, as spike 7 decided; paced tells
   whether a block fits its period. The decoder passes on both computers,
   8.2 and 6.0% of one core at 2.4 MS/s.
2. Rule 2 asks 95% of the frames 15 dB over the noise at 2.4 MS/s, where
   98.7% are found; 3.2 MS/s is offered where a receiver keeps that rate
   without losing samples, which the owner's receivers will tell in
   ADS-B's pull request.
3. ADS-B's first step keeps the correction of one bit.
4. The decoder stays Python, without a compiled part.

`tools/measure_plugins.py` reads its rules so.

Not measured: a real receiver's samples, its filter, gain and noise, and
real aircraft, whose frames belong to other people; the other signals of
1090 MHz, Mode A/C replies and interference among them; the decoder
beside the engine in one process, as it will run; and the correction's
false frames over hours, where the measure, 55 s at each rate on each
computer, found none.

## Preparing a public release

Public distribution multiplies the work. These choices are cheap now and
expensive later, so they apply from v0:

- English only in code and interface: no translations to maintain.
- Band plans by region, with no owner-specific data.
- Cross-platform code paths only.
- Secure defaults for remote access.
- Dependencies whose licences fit Radiolack's, GPL-3.0-or-later.

These costs wait for v4:

- Code signing: the Apple Developer Program (99 USD a year) with
  notarisation, and a Windows signing certificate or signing service to avoid
  SmartScreen warnings.
- Installers and updates for three systems, built on each system (GitHub
  Actions minutes are free for public repositories).
- Support and documentation for other people's receivers and drivers.
- A check that the name "Radiolack" is free to use.

## Open questions

None for now: recording and wide FM were answered on 2026-11-14 (see
Decisions). What the milestones after v3 still have to learn is in the
spikes above, each with the rule that reads its result; the plugins' own
open questions are in [`plugins.md`](plugins.md).

## Repository plan

- `rewrite` branch created from `main` on 2026-11-08.
- v0 skeleton, 2026-11-08: the airband explorer's package, tests and docs are
  removed from the branch, after [`lessons.md`](lessons.md) kept what the new
  design needs. `radiolack` serves `src/radiolack/web/` (for now a copy of the
  mockup) on 127.0.0.1 and shows it in the native window, or in a browser.
  New `AGENTS.md` and `README.md` keep the safety rules; CI runs the new tests.
- Live display, 2026-11-09: the engine computes the display FFT (NumPy, 8192
  bins, about 30 frames/s) of a simulated 2 m band and streams it over a
  WebSocket ([`protocol.md`](protocol.md)) to the interface, which draws the
  spectrum and the waterfall with WebGL2 and keeps the mockup's panels and
  interactions. The interface is plain ES modules, type-checked from their
  JSDoc. Measured in the native window on the owner's laptop (1280 × 800 CSS
  px at scale 2; other programs were busy, so CPU figures vary by about
  ±10 points between runs): 56 to 60 frames/s against 20 for the mockup, a
  frame callback of about 1 ms, and 1.05 to 1.2 cores for the whole process
  tree while streaming: about 0.5 in the WebKit web process, 0.3 on the GTK
  main thread and 0.25 for the synthetic source and the FFT. With the stream
  open and no frames, the tree takes 0.08 to 0.13 cores; a static page takes
  0.01.
- Band plan, 2026-11-09: the strip, the readouts and the Bands panel read a
  band plan file served with the interface ([`band-plan.md`](band-plan.md)):
  198 bands from 9 kHz to 6.425 GHz, 81 segments inside them, checked by the
  tests and against the sources it names. The engine still captures the
  simulated 2 m band only.
- rtl_tcp source, 2026-11-09: `radiolack --rtl-tcp [ADDRESS]` reads an
  RTL-SDR receiver through an rtl_tcp server that the user runs. The source
  state (connection, tuner, settings) reaches every interface, which can set
  the centre frequency, the sample rate and the gain (protocol version 2); a
  typed frequency or a bookmark outside the span moves the span. A refused,
  silent or lost connection is a waiting state, retried by itself, and the
  source hangs up while no interface listens. Tested against a fake rtl_tcp
  server; not yet with a receiver.
- Managed rtl_tcp, 2026-11-09: `radiolack --rtl-sdr [DEVICE]` runs rtl_tcp
  itself, on 127.0.0.1 and a free port, for each connection, and stops it
  when the source hangs up or Radiolack stops, so that the receiver stays
  free for other programs while no interface listens; on Linux, setpriv has
  the kernel stop it should Radiolack die first. A receiver that rtl_tcp
  cannot open (none found, in use, no permission) is a waiting state with
  that reason. Tested with a fake rtl_tcp program; not yet with a receiver.
  Corrected on 2026-11-17, once seen on a receiver with rtl-sdr 0.6.0,
  whose rtl_tcp ignores a SIGTERM that comes as its client leaves and is
  killed after 3 s at every stop: Radiolack ended while an idle source was
  between that SIGTERM and the kill, 2 to 5 s after its last interface
  closed, gave the kill up and left rtl_tcp holding the receiver; killed
  itself, it left rtl_tcp running too, the kernel's SIGTERM being ignored
  alike. The stop now runs to its end whatever closes the source, and the
  kernel kills rtl_tcp when Radiolack dies. On that receiver: left running
  three times out of three before, never in eight stops after, and gone
  within a second of Radiolack's own kill.
- Frequency correction and DC removal, 2026-11-09: the Source panel sets the
  receiver's correction in whole ppm, -100 to +100 (rtl_tcp command 5, sent
  at each connection like the other settings, with 0.4 s of settling after a
  change). DC removal is the engine's own setting, on by default and shared
  by every interface: it takes each block's mean off the samples before the
  FFT, which also removes a signal exactly on the centre frequency, and will
  apply to demodulation too. Tested with the fakes; not yet with a receiver.
- Type check and browser tests in CI, 2026-11-09: a second workflow, which
  runs only when the package, the tests or `pyproject.toml` change, checks
  the interface's types and runs Playwright tests in headless Chromium,
  Firefox and WebKit against the simulated band and the fake rtl_tcp
  program: the stream, the Source panel, and a change made in one interface
  showing in another. WebKit 27.2 refuses its own stylesheet for each
  `<select>` under the interface's policy, without visible effect
  (WebKitGTK 2.50 does not): the tests ignore that one message in WebKit.
  On GitHub's runner (Ubuntu 26.04, no GPU), Firefox first refused
  WebGL2: without a GPU it refuses Mesa's software renderer and needs a
  display, so the tests set its `webgl.force-enabled` preference and the
  workflow runs them under Xvfb, as checked locally with the GPU hidden.
- NFM and audio on the computer, 2026-11-09: the engine demodulates one VFO
  (protocol version 3). Overlap-save FFT filters shift the VFO to 0 Hz and
  bring the rate to 48 kHz, exactly for the usual receiver rates (2.4 MS/s
  by 1/50, 2.048 MS/s by 3/128), then keep the mode's channel, whose power
  each spectrum frame carries with the squelch's state. NFM goes through a
  discriminator, a 750 µs de-emphasis, a high-pass filter against CTCSS
  tones and a 3.5 kHz low-pass filter, to 16-bit PCM at 12 kHz for the
  interfaces that ask. The squelch, automatic (8 dB above the noise that the
  spectrum shows around the VFO) or set by hand, gates the discriminator's
  output with a 10 ms look-ahead and 5 ms fades: gating after the long audio
  filter let a burst of noise through at each close. The interface plays the
  audio with an AudioWorklet that keeps about 150 ms buffered, follows the
  engine's clock within 0.5% and resamples with a 16-tap windowed sinc
  (images below -89 dB). The VFO, mode, filter width and squelch are shared
  by every interface; the volume is each interface's own. In the native
  window the audio starts by itself; browsers start it on the first click or
  key press. On the owner's laptop (i7-7500U, other programs busy) the
  channel takes 1.8 ms per block of 1/30 s at 2.4 MS/s, 2.2 ms with the
  audio, about 6% of one core; the engine's process measured 38 to 44% of
  one core with the synthetic band, against 31 to 38% before. Raising
  glibc's mmap and trim thresholds made no measurable difference, so
  Radiolack leaves the allocator alone. Tested on synthetic I/Q, through the
  engine and the server, in three browsers and in the native window; not
  yet with a receiver. On GitHub's runner, which has no sound card or sound
  server, Firefox kept its audio context suspended, as it does locally with
  the sound server hidden: its audio library found no output channel, even
  with a null ALSA device. The workflow therefore starts PulseAudio with
  only a null sink.
- Settings and bookmarks, 2026-11-09: the engine restores at start, and
  saves a second after a change and when Radiolack stops, each receiver's
  source and demodulation settings, the bookmarks and the interface's own
  settings (protocol version 4: bookmarks, preferences and storage state).
  Files are written whole through a temporary file, synced, then renamed;
  writes run outside the event loop, and only for a file whose content
  changed. A file that is not valid JSON of a known version is renamed
  aside and Radiolack starts from the defaults; one that cannot be opened,
  or comes from a newer version, is left alone and not written until the
  next start; a failed write is tried again at the next change. These disk
  problems reach the interfaces apart from the receiver's state: Settings >
  Storage names them and the status line says when changes are not saved.
  A saved setting the receiver refuses keeps its default. The Bands panel
  adds, renames and removes the engine's bookmarks, which every interface
  shows. The tests run with a temporary settings folder.
- AM, SSB and CW audio, 2026-11-09: every mode plays; the protocol does not
  change, as `audio_modes` now lists all five. AM divides the envelope by
  the carrier's level, the higher of its averages over the 10 ms before and
  the 10 ms after each sample: the result is the modulation whatever the
  signal's strength, with no carrier left to thump at the squelch's gate,
  even where a carrier starts or stops at once (one average centred on the
  sample overshot by a third there). USB and LSB take the channel's real
  part, whose filter already keeps one sideband (the other comes out 88 dB
  lower); so does CW, the front filter putting the VFO at 700 Hz, so that a
  carrier on the VFO sounds at that pitch through a filter centred on the
  VFO. Their AGC follows the channel's power averaged over 10 ms, 10 ms
  ahead of the audio within the squelch's look-ahead, so that a sudden
  signal comes out without overshoot, and lets the gain come back at
  10 dB per second: a steady signal comes out at 0.4 of full scale from
  -30 to -80 dBFS. The AGC has this one speed; the Demod panel's AGC choice
  stays inactive. Through the synthetic band, the SSB contact plays in USB
  and vanishes in LSB, and the CW beacons sound at 700 Hz. Every mode costs
  about what NFM does: 3.6 to 4.0 ms per block of 1/30 s at 2.4 MS/s with
  the audio on the owner's laptop, CW the most, against 3.6 ms for NFM in
  the same run (other programs busy: the NFM entry measured 2.2 ms). Tested
  on synthetic I/Q and the synthetic band, and in three browsers; not yet
  with a receiver.
- rtl_tcp address in the Source panel, 2026-11-09: the address of an
  `rtl_tcp` source is one of its settings, which the Source panel's "Server
  address" field changes (settable in the source state; protocol version 4
  unchanged, as interfaces leave out the settings they do not know). A new
  address hangs up and connects there with the same settings, at once even
  while the source waits to try again; the tuner is unknown until the new
  server answers. The engine keeps one set of rtl_tcp settings with the
  address used last; an address given on the command line replaces the
  saved one, which is then written over at the next save or when Radiolack
  stops. Tested with fake rtl_tcp servers, and in three browsers against
  addresses where nothing listens. The panel's text fields show the engine's
  value once a change is sent, focus or not, and keep what the user types
  until then. Tried on 2026-11-09 with an R820T behind rtl_tcp on another
  computer, over a VPN with about 400 ms of round trip: the field moved the
  receiver to a port where nothing listens and back with the same settings.
  That link carried about 1.5 MB/s, short of the 2 MB/s of 1.024 MS/s: 16
  frames per second instead of 30, rtl_tcp dropping samples.
- Source switching, 2026-11-10: the Source panel's Receiver list switches
  between the simulated band, a receiver plugged into this computer and an
  rtl_tcp server, for every interface: the source state lists the `kinds`
  the engine can open, and a `source` message with `kind` alone switches
  (protocol version 4 unchanged). The engine keeps the settings of the
  source it leaves, closes it and opens the one used last of the chosen
  kind with its saved settings, demodulation included; it reads the new
  source only once the previous one has let the receiver go, as both may
  need the same device. `settings.json` records the source in use, which
  Radiolack opens at the next start unless `--rtl-sdr` or `--rtl-tcp` names
  one; a saved source it cannot open gives the simulated band. Tested with
  the fakes and in three browsers; not yet with a receiver.
- Debian package, 2026-11-10: `packaging/build_deb.py` builds an
  architecture-independent package with dpkg-deb alone, from the Python
  package as it is: the package in the system's `dist-packages`,
  byte-compiled at installation, the `radiolack` command, a menu entry and
  an icon. The window takes the program name `radiolack`, its application
  id on Wayland and its class on X11, so that the desktop matches it with
  the menu entry and the icon. A development version carries the time and
  commit of the last commit, and `.dirty` with uncommitted changes, so that
  a later build installs over an earlier one. A maintainer is required:
  dpkg warns about an installed package without one every time it reads its
  database. Tested by building, extracting and running the package; not yet
  installed.
- Licence, 2026-11-10: `LICENSE` holds the GPL's text as the Free Software
  Foundation publishes it (Debian's `/usr/share/common-licenses/GPL-3` is
  the same file), the README states it, and the Debian package carries the
  notice Debian expects in `/usr/share/doc/radiolack/copyright`. The Python
  package carries `LICENSE` too, built with Debian 12's setuptools (66) as
  with the latest (84), but `pyproject.toml` does not name the licence: its
  SPDX form needs setuptools 77, so Debian 12's would refuse the README's
  installation without build isolation, and the older table form is
  deprecated, with 18 February 2027 as setuptools' deadline.
- Leftovers, 2026-11-10: the window's WebKit context is ephemeral, so
  WebKitGTK no longer fills `~/.local/share/radiolack` and
  `~/.cache/radiolack` with a cache and storage that the interface does not
  use; checked in Xvfb with empty XDG folders, the page still loading. The
  programs the tests start that import the test package, such as the fake
  rtl_tcp, keep the run's settings folder instead of leaving one of their
  own in the temporary folder each time a signal stops them.
- v0 merged into `main`, 2026-11-10, with a merge commit that keeps the
  rewrite's commits as they are. The airband explorer stays in the history
  at commit `f0e1cf6`; work continues on `main`, and the `rewrite` branch is
  no longer used.
- Versions and tags, 2026-11-10: `packaging/release.py` makes a release on
  `main` (version commit, annotated tag, next development version) and
  pushes nothing; `tests/test_release.py` runs it against a local bare
  repository. Tags: `v0.1.0` on the airband explorer (`f0e1cf6`, whose
  version was 0.1.0) and `v0.2.0` on v0.
- v0 accepted, 2026-11-10: the owner installed the Debian package of
  v0.2.0 and checked v0 on their computer, with one check left, an analog
  NFM voice (see Milestones).
- Published packages, 2026-11-10: GitHub Actions builds the Debian package
  twice and compares the builds, byte for byte (every file carries the last
  commit's date), installs it with apt on Debian 12 and 13 and Ubuntu 24.04
  and 26.04, checks it there from the outside (`packaging/smoke_test.py`:
  127.0.0.1 only, Host and Origin refusals, interface and its
  Content-Security-Policy, stream, clean stop, and the window's toolkit
  under Xvfb), removes it and checks it with lintian. On a `vX.Y.Z` tag,
  `release.yml` checks the tag, runs every check on its commit without any
  cache, then publishes the package that the build made, with its checksum,
  on the tag's release page. The package gained a manual page and a
  changelog. Every action is pinned to a commit; Dependabot, actionlint and
  zizmor watch the workflows. Tested locally (two identical builds, the
  smoke test against the package's files, the release scripts against a
  fake GitHub command); not yet on GitHub.
- First published release, 2026-11-10: the repository is public, with the
  protections the owner set: the `release` environment, which only the
  owner approves; rules that keep `main` and the release tags from being
  deleted or rewritten; immutable releases; actions limited to GitHub's and
  zizmor's, pinned to commits; and a read-only workflow token. v0.2.1 is the
  first release that the Release workflow published. It carries an
  attestation of its build, and a rebuild from its tag on Debian 12 gives
  the same package, byte for byte.
- APT repository, first part, 2026-11-10: `packaging/apt_repository.py`
  builds and signs the repository (see Decisions); its tests sign with
  throwaway keys and read the repositories with apt-get run as a normal
  user, and the Package workflow installs the package on each system from a
  repository signed with a key made for the run. Tested with apt 2.6 and
  gpgv: a changed index, a changed Release file, another key and a changed
  package are all refused.
- APT repository, second part, 2026-11-10: the owner made the repository's
  key (an Ed25519 primary key kept offline, which only certifies, and a
  signing subkey that expires on 2029-11-09); the package adds the
  repository's source and key; `packaging/publish_apt.py` publishes a
  release on `gh-pages`. Tested locally: apt 2.6 reads the source, fails
  without its key (hence the key's place), and the command publishes only
  a release that its tag rebuilds, in a repository that the key signed.
- APT repository online, 2026-11-10: the owner published v0.2.1 with
  `publish_apt.py`, which started the `gh-pages` branch, and turned GitHub
  Pages on for it; then released v0.3.0, the first release that carries the
  repository's source and key, and published it there too. Checked: the
  served files are the branch's, the signatures check out with the key that
  the package carries, and apt-get over HTTPS lists both releases and
  downloads them as published.
- Update alert, 2026-11-10: at start, unless turned off, the engine checks
  the APT repository for a newer version (`updates.py`), and the interface
  says so at the top of the waterfall until closed; Settings > Updates shows
  the latest check's outcome, checks again and turns the check at start off.
  Protocol version 5. The tests run apt itself against repositories signed
  with throwaway keys, and the Package workflow checks the installed
  package's check against the published repository on each system.
- APT source, 2026-11-10: `apt update` noted at each run that the
  repository has no index for the computer's architectures (amd64, and
  i386 where it is added), as the repository lists only `all`. apt leaves
  such notes out when its output is not a terminal, which hid them from
  the checks. From 0.4.1, the source names `Architectures: all`, and a
  test runs apt with `quiet=0` against it; dpkg replaces the source at the
  upgrade, unless the user changed it.
- Remote access, first part, 2026-11-11: Settings > Remote access turns it on
  (`remote.py`, and a second HTTPS server in `server.py` that shares the
  engine), shows the addresses, the code, the paired devices and the
  authority's fingerprint, and a device that is not paired gets a pairing
  page, which offers the certificate and asks for the code. Protocol
  version 6. A tap starts the audio once the finger leaves the screen, as
  Safari on the iPhone requires (moved forward from the iPhone step). The
  tests check the certificates' chain and name constraints with OpenSSL,
  the refused peers, hosts, origins, codes, cookies and plain HTTP, the
  remote devices' rights, and turning on and off on 127.0.0.1; the browser
  tests pair a device and share the receiver with it; the Package workflow
  turns remote access on in each system's container. Checked on an iPhone
  on 2026-11-11, on a home Wi-Fi: the certificate, pairing, shared tuning
  and audio work by the computer's address. By its `.local` name, which
  Avahi also gives the computer's IPv6 address, where remote access does
  not listen, Safari opened nothing, so Settings gives the addresses first.
  The audio asks Safari for its "playback" session, which iOS plays with
  the ringer switch on silent; with it, the iPhone kept playing with its
  screen locked on 2026-11-12 (spike 2).
- Remote access, lighter stream, 2026-11-12: remote devices get half the
  spectrum frames, in at most 2048 bins (`engine.py`, `fewer_bins` in
  `spectrum.py`), over a deflated stream that keeps at most 16 KiB unsent
  (`server.py`); the waterfall repeats the latest frame to keep its speed
  (`main.js`). The tests check the remote frames' count, bins and mean
  power, the deflate negotiation and the inflated size limit, the send
  limits, and in the browsers the device's frame rate. A proxy that slows
  the link to 250 kbit/s, in a measurement outside the tests, showed the
  delay growing without end before (15.6 s after 60 s) and staying near
  5 s after. In headless browsers, software WebGL draws too few frames a
  second to measure the waterfall's speed; WebKit showed 22 to 24 lines a
  second from 12 to 13 frames a second.
- Held audio, 2026-11-12: through the VPN, the owner's iPhone stayed silent
  after each page load until a tap on the Demod button. Safari holds the
  audio until a gesture, and only the Demod panel said so, while phones
  hide the status line. As the owner asked, touch screens now show a
  speaker at the top right (under the menu buttons in landscape), crossed
  out while the page plays no sound (audio held, or volume 0) and with
  waves while it plays (`index.html`, `style.css`, `main.js`). A tap starts
  held audio, mutes by setting the volume to 0, as the Demod panel's slider
  would, so that the engine stops sending audio, or brings the volume back.
  It shows for touch input (`pointer: coarse`) rather than for iOS alone:
  other phone browsers may hold the audio too, and a mute within reach
  helps on any phone. Browser tests check it held and tapped, then muted
  (no more audio frames) and unmuted, with touch input in the three
  browsers, and that a page used with a mouse does not show it. Checked on
  the owner's iPhone on 2026-11-12.
- Remote access without a window, 2026-11-12: `radiolack --remote [PORT]`
  turns remote access on at start (`cli.py`, `LocalServer.turn_on_remote`
  in `server.py`), prints the addresses, the fingerprint and the code, and
  exits with status 1 when remote access cannot turn on. The tests run it
  on 127.0.0.1, with and without a port, and without an address or on a
  busy port; `smoke_test.py --remote` starts Radiolack with it and pairs a
  device with what it printed, in CI's containers or a network namespace
  of its own.
- Interface settings per device, 2026-11-12: a remote device's interface
  gives the engine its preferences too, which the engine keeps in the
  device's record in `remote.json` (`remote.py`, with their checks in
  `preferences.py`) and sends to that device's next interfaces; a device
  that gave none gets this computer's (`engine.py`, `server.py`,
  `main.js`). Protocol version 6 and the files' format version 1 stay. The
  tests check that a device starts from this computer's preferences, then
  keeps its own apart from this computer's and the other devices', across
  a restart, and loses them once forgotten, unused for 90 days or signed
  out by a new code, in the engine and through remote access's server; and
  in the three browsers, that a device's palette outlives a reload of its
  page while this computer's stays as it was.
- Detection in the engine, 2026-11-12, v2's first pull request:
  `scanners.py` finds the signals in the engine's spectra, at their full
  resolution, and keeps their list and the ignored frequencies; the engine
  sends every interface the scanner state and the list, at most once a
  second, and saves the settings with the others (`engine.py`,
  `server.py`). The Peaks tab, the spectrum's marks and Ignore show the
  engine's list (`stream.js`, `main.js`), and the interface's own detection
  is gone with its saved threshold. Levels below -150 dBFS count as
  -150 dBFS: rounding errors of samples without noise, such as the test
  source's, made a pattern that read as signals. Protocol version 6 stays,
  the hello listing `peaks`. The tests check the search on synthetic
  spectra, the list's rules, the engine's list for every client, remote
  ones included, the settings' checks, their saving and the rate of the
  list; checked by hand in a browser on the simulated band.
- Memory scan in the engine, 2026-11-12, v2's second pull request:
  `scanners.py` watches the ticked bookmarks of the span in the engine's
  spectra, each one's power in its mode's passband against the local noise
  there, and follows the scan's states; the engine tunes the VFO, with the
  bookmark's mode and that mode's filter width, for every client, keeps
  reading without any client while the scan runs, and stops it when an
  interface tunes by hand, changes the span or the source, or when no
  ticked bookmark is left in the span (`engine.py`). The scanner state
  carries the resume time, saved with the settings, the scan that runs, why
  the latest stopped and the memory scan's state, and the `scanner` message
  starts and stops it (`stream.js`). The Bookmarks tab drives the engine's
  scan and marks the ticked bookmarks outside the span, and the status
  line names the scan (`main.js`); the interface's own scan is gone, with
  its dwell and its saved resume time. Protocol version 6 stays, the hello
  listing `memory`. The tests check the channels' levels against the
  spectrum's calibration, the scan's states, the engine's scan for every
  client, its stops and its run without any client, and in the three
  browsers, two interfaces following a scan until one tunes by hand;
  checked by hand in a browser on the simulated band.
- Observations and the History tab, 2026-11-12, v2's third pull request:
  `observations.py` keeps the channels where the engine found signals,
  from the signals listed in each search, with the times, transmissions,
  active time, highest margin and hours of each, at most 2000 for 90 days;
  the engine records them, except on the simulated band, keeps them in
  `observations.json`, written at most every 10 minutes, after a clear and
  at stop, and answers an interface's `observations` message, a paired
  device's included, with them, after forgetting one channel or all if
  asked (`engine.py`, `server.py`, `store.py`). The History tab lists them
  with Tune, Bookmark and Clear, asks for them while it shows and confirms
  each clear with a second press, as `window.confirm()` would stop the
  page's audio (`stream.js`, `main.js`). Protocol version 6 stays, the hello
  listing `history`. The tests check the recording rules, the forgetting,
  the file's checks, the engine's recording, its refusals, the file's
  writing at most every interval and at stop, and in the three browsers,
  Tune, Bookmark and the confirmed clears from two interfaces; checked by
  hand in a browser on the simulated band with a prepared file, at a
  phone's width too.
- Sweep in the engine, 2026-11-12, v2's fourth pull request:
  `scanners.py` places the sweep's windows across a range and follows its
  progress, each window's two searches, the next window and the passes,
  leaving a window whose samples do not come; detection averages half the
  time per window for each search while it sweeps. The engine steps the
  receiver from window to window, for every client and without any client,
  brings the receiver and the VFO back when a client stops it or the
  receiver refuses a window, stops it when an interface tunes by hand or
  chooses another source, and saves the receiver's settings as they will
  be once back; one scan runs at a time (`engine.py`). The scanner state
  carries the range and the time per window, saved with the settings, the
  sweep's progress and the scan that the stop reason is about, and the
  `scanner` message changes them and starts the sweep (`stream.js`). The
  Sweep tab sets the range and the time per window, starts and stops the
  sweep and shows its pass and window, and the status line names it
  (`index.html`, `main.js`). A centre frequency or sample rate changed by
  hand now stops a scan at once, from the settings asked of the source
  rather than those of its samples, which on rtl_tcp came 0.4 s later and
  let the memory scan tune the VFO meanwhile. Protocol version 6 stays, the
  hello listing `sweep`. The tests check the windows and their coverage of
  the range, the sweep's steps, the engine's sweep with a fake receiver
  that tunes and with the fake rtl_tcp, whose carriers sit at fixed
  frequencies, its stops, returns and refusals, its run without any client,
  one scan at a time, and in the three browsers, two interfaces following a
  sweep of the fake rtl_tcp program until one stops it; checked by hand in
  a browser against the fake rtl_tcp program.
- Memory scan across windows, 2026-11-12, v2's fifth pull request:
  `scanners.py` places the windows that the ticked bookmarks within a
  receiver's reach take, as few as it finds, and follows the memory scan
  from window to window, leaving a window whose samples do not come. The
  engine plans the windows from the span where the scan started, and again
  when the ticked bookmarks or the receiver's range change; it asks the
  receiver for each window in turn while the scan watches, for every
  client and without any client, watches only the bookmarks of the span
  asked of the receiver, brings the receiver and the VFO back when the scan
  stops while watching once it moved the receiver, and saves the
  receiver's settings of the scan's start while either scan runs
  (`engine.py`). The scanner state's `memory.watched` lists every bookmark
  that the scan visits, with the number of windows and the window visited
  (`stream.js`); the Bookmarks tab shows the window and marks the ticked
  bookmarks beyond the receiver's reach (`index.html`, `main.js`).
  Protocol version 6 stays. The tests check the windows' placement and
  coverage, the visits' steps, the engine's visits with a fake receiver
  that tunes and with the fake rtl_tcp, its stops and returns, and in the
  three browsers, two interfaces following a memory scan of the fake
  rtl_tcp program across windows until one stops it; checked by hand in a
  browser against the fake rtl_tcp, with a carrier on a bookmark of
  another window: the scan stays on it, and a stop while it watches brings
  the receiver back; at a phone's width too.
- WFM, 2026-11-14, v3's first pull request: `demod.py` adds the WFM mode.
  Its front filter brings the rate to 320 kHz (2.4 MS/s by 2/15, 2.048 MS/s
  by 5/32), flat to 125 kHz and 70 dB down from 160 kHz, so that nothing
  folds into the widest channel; the discriminator is full scale at 75 kHz
  of deviation, and the audio filter at 320 kHz applies the 50 µs
  de-emphasis, with unit gain at the lowest frequencies, keeps 40 Hz to
  15 kHz, below the stereo pilot, and brings the audio to 32 kHz. The
  demodulator starts again with WFM's rates going into or out of WFM. WFM
  takes filter widths of its own, 50 to 250 kHz; a mode that the width in
  use does not suit takes its usual width unless the change gives one, so
  that the settings saved in WFM come back. A station fills the spectrum
  around the VFO where the automatic squelch read the noise, which then
  never let it open: in WFM the noise is read beyond the channel's edges,
  on the quieter side, as a neighbouring station may fill the other
  (`spectrum.py`, `engine.py`), and the memory scan reads a WFM bookmark's
  noise the same way (`scanners.py`). The interface gains the WFM button
  and widths (`index.html`, `main.js`), and the band plan gives FM
  broadcast WFM. Protocol version 6 stays: an older interface ignores the
  settings of a mode it does not know and plays the audio at the rate its
  frames give. On the owner's laptop (i7-7500U) the demodulator takes about
  17% of one core in WFM at 2.4 MS/s with the audio, against 7% in NFM; its
  audio filter, 13,765 taps at 320 kHz, about 6%. The audio lags its
  samples by about 40 ms, as in NFM. The tests check a de-emphasized tone at
  its deviation, the audio band without the pilot or its fold, the audio
  rates through mode changes, the filters' passbands and rejection, the
  widths, the noise read beyond a wide channel on the quieter side, and in
  the engine, on a fake receiver with a wide signal, the automatic squelch
  that opens on the station and not on the noise, and a memory scan that
  stops on a WFM bookmark.
- `--scan`, 2026-11-14, v3's second pull request: `--scan memory` or
  `--scan sweep` starts that scan at start, with its saved settings, once
  remote access is on and before the window or any interface opens
  (`cli.py`), through the server (`LocalServer.start_scan`, `server.py`)
  and the engine (`Engine.start_given_scan`, `engine.py`), as an
  interface's Start does: the engine then reads the receiver without any
  client. A scan that cannot start is printed on the error output, the
  scanner state's `stopped` gives `start`, with the scan in
  `stopped_scan`, which the interface shows once the cause it already
  shows is gone (`main.js`), and Radiolack runs on without it, its exit
  status unchanged. Until an rtl_tcp receiver answers, its range is
  unknown: every ticked bookmark and every window then lies within reach,
  and a scan started at start stops as one that an interface started, for
  want of a ticked bookmark within the range or on a refused window,
  which the output now tells in both cases. Protocol version 6 stays: an
  older interface shows the new reason as a plain stop. The tests check,
  against the fake rtl_tcp, both scans running without any client and
  filling the History, the sweep with its saved range; the refusals, said
  to the caller and in the scanner state, with the engine idle; the
  server's and the command line's messages, the scan started before the
  window, and the receiver read at start without any interface.
- Remote access that follows the addresses, 2026-11-14, v3's third pull
  request: while on, remote access looks at this computer's private
  addresses every 10 s (`RemoteListener`, `server.py`), which costs a few
  system calls and sends nothing. Once they change, it closes the remote
  streams with code 1012 (Service Restart), which the interfaces take for a
  drop, then listens on the new addresses with a new certificate, with the
  same port, code and authority: the devices on an address that remains
  reconnect by themselves. Without an address, or where it cannot listen,
  as on a port that another program holds on a new address, remote access
  stays on and listens nowhere: its state is on, without an address and
  with the reason, which Settings shows in place of the address
  (`main.js`); the output says it once, and a refused address is tried
  again at each check. Turning on still needs an address, so that
  `--remote` without one still exits with status 1. Remote access also
  listens on a private network that a laptop joins while it is on, which
  README.md tells: turn it off before joining a network you do not trust.
  Protocol version 6 stays: an older interface takes the new close code
  for a drop. The tests move remote access between 127.0.0.1 and
  127.0.0.2, both loopback on Linux, through a stand-in for the list of
  addresses, checked every 50 ms: an address that comes, with a
  certificate that names it, and one that goes; a device that reconnects
  on the address that remains; no address at all, then another one; a
  busy port on a new address, tried again until free; nothing followed
  once off. A browser test shows Settings while remote access listens
  nowhere.
- The service, 2026-11-14, v3's fourth pull request: the package installs
  `packaging/radiolack.service` in /usr/lib/systemd/system, where lintian
  on Debian 13 wants units, and `build_deb.py` writes out the maintainer
  scripts that debhelper's `dh_installsystemd --no-enable --no-start`
  would: postinst records the unit's links with deb-systemd-helper, enables
  it again after an upgrade only when the administrator had, reloads
  systemd and, after an upgrade, restarts it when it runs (`try-restart`);
  prerm stops it before a removal; postrm reloads systemd after a removal
  and, when purged, removes its links and its state directory, both
  `/var/lib/private/radiolack` and the `/var/lib/radiolack` link that
  `DynamicUser` makes. The sandbox needed one exception: setpriv, which
  stops rtl_tcp with Radiolack, calls capset even for `--pdeathsig` alone,
  which `~@privileged` refuses; capset is allowed again, harmless without
  any capability (setpriv was checked with every capability set empty).
  The whole test suite passes under the unit's sandbox in user mode
  (`systemd-run --user`), apart from what user mode cannot give: the
  dynamic user, plugdev, the device policy and the dropped capabilities;
  `systemd-analyze security` rates it 1.7 (OK) on systemd 252. A user
  without a home folder, as the service's, has / as its home, so that
  Settings showed `~/var/lib/radiolack`: it now shows the whole folder.
  README.md says that the interface on 127.0.0.1:8080 answers every
  account of that computer, as Radiolack's does on any computer. The tests
  check the unit's file and sandbox, run `systemd-analyze verify` where it
  is, and run the maintainer scripts on a copy of the package's files: the
  system's deb-systemd-helper with `DPKG_ROOT` for the links and the purge,
  stand-ins for the commands that act on this computer for the restart and
  the stop. package.yml checks the unit installed and not enabled, and the
  enabling and state kept by the removal and removed by the purge. The
  owner checks the sandbox with the receiver, the start at boot and the
  restart after an upgrade.
- Recording the audio, 2026-11-14, v3's fifth pull request:
  `recordings.py` writes each recording from a thread of its own, so that a
  slow disk never holds up the receiver. The engine hands it each block's
  audio, from the block after the start; the thread writes what came every
  0.5 s, then rewrites the WAV header with `pwrite`, so that a crash leaves
  a file that plays, and checks the free space every second with
  `fstatvfs`. More than 16 MiB of audio waiting for the disk, about 11
  minutes at 12 kHz, stops the recording as a disk too slow for it. The
  file is made with the first audio (`O_EXCL`, `O_NOFOLLOW`, mode 0600), so
  that a recording stopped before any audio leaves none, and the first
  block's rate is the recording's: another one stops it. A recording keeps
  the engine reading without any client, as a scan does, and its state
  reaches every client each second while it runs, with its length and
  size. The engine tells the output why a recording stopped by itself, as
  no interface may be open to show it. The default folder is made when
  needed, 0700; a chosen folder must exist. The protocol stays at version
  6: the hello's `recording`, the recording state, the recordings and the
  `recording` and `recordings` messages are new, and an older interface
  ignores them. The list reads the folder in a worker thread: the latest
  500 regular files named as recordings, links left out, with their start,
  frequency and mode from their names, which must hold a real date, and
  their length from their headers. Downloads (`GET /recordings/<file>`,
  on the loopback server and, for paired devices, on remote access's)
  open the file without following a link and serve only a regular file
  named as a recording, never the one that runs. The window saves a
  download through WebKitGTK's `decide-destination`, as WebKit's own
  default fails on a name already taken, then tells the page with a
  `radiolack-download` event. The interface shows sizes in binary units,
  as the limits are (2 GiB, 4 GiB), and the status line keeps the reason
  of a recording that stopped by itself until the next one starts. The
  unit gets `XDG_DATA_HOME=%S`, so that the service's recordings go to
  `/var/lib/radiolack/recordings`, which the purge already removes; a
  folder elsewhere needs `ReadWritePaths=` in the unit, which README.md
  shows. The tests record the fake rtl_tcp and synthetic sources into
  temporary folders: the file and its header after each write, the stops
  (a client, the simulated band, a new rate, the space, the WAV limit, a
  disk error, a disk too slow), the recording without clients, the close,
  the list and its limits, the deletion, the downloads and their
  refusals, the folder's choice, checks and saving, a paired device that
  records and downloads but does not choose the folder, the window's
  downloads through stand-ins, and in browsers, the panel, the list,
  Download, Delete and the folder.
- Recording the raw I/Q, 2026-11-14, v3's sixth pull request: `rtltcp.py`
  hands every sample that it keeps, after the settling that follows a
  change, to a tap, in whole I/Q pairs (a chunk's odd byte waits for the
  next), with the setting they were read with and whether they follow the
  previous ones; a retune, a new correction and a new connection leave a
  gap. `recordings.py`'s I/Q recording writes them from a thread of its
  own, as the audio's: the `.sigmf-data` file holds the bytes as rtl_tcp
  sent them (`cu8`), and the `.sigmf-meta` file, in SigMF 1.0.0, which
  Inspectrum and SDRangel read, the sample rate, the receiver
  (`core:hw`: RTL-SDR and the tuner that rtl_tcp names) and a capture for
  each gap or new centre frequency: its first sample, its frequency and
  its first sample's time in UTC, the arrival less the chunk's length, to
  the millisecond. The metadata is written whole (a temporary file, fsync,
  rename, then the folder's fsync) with the first samples, within 5 s of a
  new capture and at the end, so that a crash leaves one that reads the
  data, short of its latest captures at worst. More than 64 MiB waiting
  for the disk, about 14 s at 2.4 MS/s, stops the recording as a disk too
  slow for it. The engine sets the tap with the recording and removes it
  with the stop; a new sample rate, which the tap's samples confirm,
  stops it (`sample_rate`), as do another rtl_tcp address and another
  kind of source (`receiver`), while the audio's recording goes on. The
  name carries the centre frequency and the sample rate of the start
  (`..._145.000000MHz_2.400000MSps.sigmf-data`), and its number skips a
  name whose data or metadata is taken. The list shows the data files,
  with their rate, their length from their size and their metadata's
  name; a metadata file without its data is not listed. Delete removes the
  metadata, then the data; right after a stop, it waits for the
  recording's thread, whose last metadata would otherwise come back. The
  downloads serve both files as `application/octet-stream`, so that
  browsers keep their names. Protocol version 6 stays: the hello's
  `recording` gains `iq`, the recording state `iq`, the stops
  `sample_rate` and `receiver`, and the list's entries `rate_hz` and
  `meta`, which an older interface ignores. The Record panel gains Record
  I/Q and its row, the status line says which recordings run, and an I/Q
  recording's entry gives Data and Metadata. The tests check the tap
  (whole pairs, their settings, the gaps, its removal, a tap that fails),
  the files against known samples, the captures and the metadata's
  timing, the names taken, the space, a disk error and the disk too slow;
  in the engine, on the fake rtl_tcp, a capture for a retune and for a
  correction, each holding its setting's samples, the stops and the
  refusals (the simulated band, a source without raw samples), both
  recordings at once, the downloads and deletions refused while one runs,
  a deletion right after the stop, and the close; the server's downloads,
  a paired device that may start one, and in browsers, Record I/Q, Data,
  Metadata and Delete.
- Next steps: with interface settings per device, v1's planned work is
  done, and Opus waits for a mobile link that shows dropouts (see
  Decisions, 2026-11-12). With the memory scan's visits to the ticked
  bookmarks outside the receiver's span, v2's planned pull requests are
  done too, and with the raw I/Q's recording, v3's. Left: the owner's
  acceptance of v1, of v2 and of v3 with the receiver (see Milestones),
  v3's on the computer next to the receiver, where the I/Q recorded there
  opens in another SDR program at the right frequency.
- `data/` stays untracked and untouched; `data/airband-peaks.json` is never
  written, replaced or deleted.
