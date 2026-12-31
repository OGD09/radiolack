/*
 * Engine stream: the WebSocket that brings spectrum frames, audio, the fine
 * spectrum's frames when this interface asks, the source state, the
 * demodulation settings, the bookmarks, the scanner state, the
 * signals the engine found, the saved preferences, the recording state, the
 * storage state, the update state, remote access's state and the SoapySDR
 * devices from the engine, and the observations, the recordings, a problem report, the
 * measure of a carrier and the check of the rtl-sdr driver when this
 * interface asks, and takes this interface's changes, its preferences, its
 * request for audio, its recordings, its update requests, its remote access
 * settings, its report requests, its carrier measure and driver check
 * requests, its request for the fine spectrum and its SoapySDR device
 * requests to it
 * (docs/design/protocol.md). It ignores binary frames of a kind it does not
 * know.
 * It reconnects by itself after a disconnection. On a device that remote
 * access serves, the engine sends neither the storage, update nor remote
 * access state, nor the recordings folder, nor a problem report, and takes
 * none of their changes; it keeps that device's preferences apart from this
 * computer's.
 */

import { decodeDrm } from './drmstate.js';
import { decodeDrmPage } from './journaline.js';
import { decodeDrmSlide } from './slideshow.js';

export const PROTOCOL_VERSION = 9;
const FRAME_KIND_SPECTRUM = 1;
const FRAME_VERSION = 2;
const HEADER_BYTES = 40;
const FLAG_SQUELCH_OPEN = 0x1;
const FRAME_KIND_AUDIO = 2;
const AUDIO_VERSION = 1;
const AUDIO_HEADER_BYTES = 16;
const FRAME_KIND_FINE = 3;
const FINE_VERSION = 1;
/** The fine spectrum's cover, on each side of a fine frame's centre, in frame widths. */
export const FINE_COVER = 0.4;
const RETRY_FIRST_MS = 250;
const RETRY_MAX_MS = 4000;
const CLOSE_NOT_PAIRED = 4001;  // a remote device that is not paired, or no longer
const CLOSE_REMOTE_OFF = 4002;  // the computer turned remote access off
const SOURCE_STATUSES = ['connecting', 'streaming', 'waiting', 'idle'];
const SETTINGS = ['address', 'hf_input', 'converter_lo_hz', 'converter', 'centre_hz', 'sample_rate_hz', 'gain_db',
  'stage_gains_db', 'antenna', 'ppm', 'device_settings', 'driver_pll', 'rtl_agc', 'bias_tee', 'dc_removal'];
const SETTING_TYPES = ['bool', 'choice', 'number'];
const HF_INPUTS = ['none', 'q', 'i', 'tuner'];
const DRIVER_PLLS = ['unknown', 'truncating', 'rounding'];
const CONVERTERS = ['none', 'up', 'down', 'down_inverted'];
const COMMANDS = ['source', 'demod', 'audio', 'fine', 'bookmark', 'scanner', 'observations', 'scans', 'preferences',
  'recording', 'recordings', 'update', 'remote', 'report', 'carrier', 'devices', 'calibration', 'rtl_devices',
  'radio', 'plugin', 'antenna_position', 'map_tiles', 'follow', 'satellite', 'satellite_elements', 'drm',
  'entity_names', 'schedule', 'lora_keys'];
const DEVICE_SEARCHES = ['never', 'searching', 'done', 'failed', 'unavailable'];
const UPDATE_STATUSES = ['idle', 'checking', 'current', 'available', 'installed', 'failed', 'unavailable'];

/**
 * @typedef {object} SpectrumFrame
 * @property {number} sequence          wraps at 2^32
 * @property {number} centreHz
 * @property {number} rateHz            sample rate: the width of the frame
 * @property {number} dbMin             level of code 0, dBFS
 * @property {number} dbStep            level step per code, dB
 * @property {number | null} levelDb    power in the VFO's channel, dBFS; null: nothing received there
 * @property {number | null} squelchDb  squelch threshold in use, dBFS; null: not known yet
 * @property {boolean} squelchOpen
 * @property {Uint8Array} codes         one code per bin, lowest frequency first
 */

/**
 * The fine spectrum of the VFO's channel (docs/design/protocol.md): bin `i`
 * of `n` is centred on `centreHz - widthHz / 2 + i * widthHz / n`, on the
 * air. Its cover, where the engine's front filter passes the signal, is
 * `FINE_COVER * widthHz` on each side of `centreHz`, its last 3 kHz falling
 * by up to 3.1 dB at 48 kHz; the bins beyond it show the filter's stopband,
 * not the air. `centreHz` is the VFO, or in CW the VFO less the CW pitch,
 * 700 Hz.
 * @typedef {object} FineFrame
 * @property {number} sequence          wraps at 2^32, shared by every interface's fine frames
 * @property {number} centreHz          the frequency on the air of bin `n / 2`
 * @property {number} widthHz           the width of the frame on the air: the channel's rate
 * @property {number} dbMin             level of code 0, dBFS
 * @property {number} dbStep            level step per code, dB
 * @property {Uint8Array} codes         one code per bin, lowest frequency first
 */

/**
 * Audio that follows the previous frame unless `position` says otherwise.
 * @typedef {object} AudioFrame
 * @property {number} position  of the first sample, counted at `rateHz`; wraps at 2^32
 * @property {number} rateHz
 * @property {ArrayBuffer} pcm  16-bit signed little-endian mono samples
 */

/**
 * The demodulation settings, shared by every interface.
 * @typedef {object} DemodState
 * @property {number} frequencyHz   the VFO
 * @property {string} mode          one of `modes`
 * @property {number} bandwidthHz   the channel filter's width
 * @property {number} squelchDb     the threshold set by hand, dBFS
 * @property {boolean} squelchAuto  the threshold follows the noise instead
 * @property {string[]} modes       modes the engine takes
 * @property {string[]} audioModes  modes it demodulates to audio; the others are silent
 * @property {boolean | null} samLocked  in SAM, whether it holds its carrier; null in the other
 *   modes, and from an engine older than SAM
 * @property {boolean | null} notch  whether the automatic notch is on, which acts in AM, SAM, USB
 *   and LSB only; null from an engine older than the notch
 * @property {number | null} notchLines  while the notch acts, the lines it removes now, 0 to 4;
 *   null otherwise
 * @property {boolean | null} blanker  whether the noise blanker is on, which acts in every mode;
 *   null from an engine older than the blanker
 * @property {number | null} blankerImpulses  while the blanker is on, the impulses it zeroed in the
 *   latest second; null otherwise
 * @property {import('./drmstate.js').DrmState | null} drm  in DRM, its state; null in the other modes,
 *   before the first block and from an engine older than DRM
 */

/**
 * Changes to ask of the engine; the others stay as they are.
 * @typedef {object} DemodChanges
 * @property {number} [frequencyHz]
 * @property {string} [mode]
 * @property {number} [bandwidthHz]
 * @property {number} [squelchDb]
 * @property {boolean} [squelchAuto]
 * @property {boolean} [notch]
 * @property {boolean} [blanker]
 * @property {number | null} [drmService]  DRM's audio service to play, by its id among `drm.services`, or null for the first
 */

/**
 * A named frequency with a mode, shared by every interface. Its id lasts as
 * long as the engine runs.
 * @typedef {object} Bookmark
 * @property {number} id
 * @property {number} frequencyHz
 * @property {string} name
 * @property {string} mode
 * @property {boolean} scan     the memory scan stops here
 * @property {number | null} category  its category's id, or null: uncategorized
 */

/**
 * A band plan that the engine offers: its name in the protocol, `id`, which
 * names its file, `bandplan-ID.json`, and the name it gives itself.
 * @typedef {object} BandPlanChoice
 * @property {string} id
 * @property {string} name
 */

/**
 * One of a plugin's settings, as the hello describes it: a `bool`, a
 * `choice` among its options or a `number` within its range, [lowest,
 * highest, step], the step 0 for none; a `planned` number takes its value
 * from the band plan in use until given one, its default standing for the
 * plan's; a setting with a `group` shows under that heading, beside the
 * settings that share it, "" for none.
 * @typedef {object} PluginSetting
 * @property {string} key
 * @property {string} name
 * @property {'bool' | 'choice' | 'number' | 'text'} type
 * @property {boolean | string | number} default
 * @property {{value: string, name: string}[]} options
 * @property {[number, number, number] | null} range
 * @property {boolean} integer
 * @property {boolean} planned
 * @property {string} group
 * @property {string} hint  what its empty field shows, a number's or a text's
 */

/**
 * A plugin that the engine offers, as its hello lists it: its `id`, which
 * the radios and the plugin message name it by, its name, its family,
 * `open` or `private`, what it decodes by default, `audio`, `channel` or
 * `receiver` (or a newer engine's kind), and every input a setting may
 * choose, the VFO's modes that it decodes from the audio, none for any,
 * whether it may reserve its receiver, the views of its results, `table`,
 * `journal`, `map` and `images`, what its entities are called, one and several, and
 * how long the map's tracks of them last, the standard format of the
 * journal it may save, such as "TNC2", or null for one that saves none, its
 * settings, those that a press on its suggestion sets, by the band plan's
 * type of the entry, "" for any other type, its local outputs, none
 * from an engine older than them, its transmit functions, shown greyed,
 * none from an engine older than them, and the groups that its table
 * shows its entities in, each a value of their `family` field and its
 * heading, none for a table in one piece, and whether the user may name its
 * entities, each by its `name_key` field, false from an engine older than
 * the names, and the lines shown under some of its settings' headings,
 * such as the ISM sensors' privacy line, none from an engine older than
 * them.
 * @typedef {object} PluginEntry
 * @property {string} id
 * @property {string} name
 * @property {'open' | 'private'} family
 * @property {string} input
 * @property {string[]} inputs
 * @property {string[]} modes
 * @property {boolean} reserves
 * @property {string[]} views
 * @property {{one: string, several: string}} entityNames
 * @property {number} trackS
 * @property {string | null} journal
 * @property {PluginSetting[]} settings
 * @property {Record<string, Record<string, boolean | string | number>>} suggested
 * @property {LocalOutput[]} outputs
 * @property {TransmitFunction[]} transmit
 * @property {TransmitPart | null} transmitPart  what they share, LoRa's; null for the others
 * @property {{value: string, name: string}[]} groups
 * @property {boolean} names
 * @property {{group: string, text: string}[]} notes
 * @property {boolean} mapOncePlaced  its map shows only while one of its entities has a position
 * @property {string} journalName  what its journal's view is called: Journal, the pagers' Messages
 * @property {boolean} keys  it reads with the keys that the user types, LoRa's
 */

/**
 * One of a plugin's transmit functions, as the hello lists it
 * (docs/design/outputs-and-transmit.md, The interface): its id, its name,
 * such as "Position beacon", a line of what it does, and its settings,
 * each a label and its value as text. Radiolack does not transmit: the
 * interface shows them greyed.
 * @typedef {object} TransmitFunction
 * @property {string} id
 * @property {string} name
 * @property {string} line
 * @property {{label: string, value: string}[]} settings
 */

/**
 * What a plugin's transmit functions share, for one that transmits a part
 * of what it hears alone, LoRa's: which part, a line for Why?'s card, and
 * the settings of them all.
 * @typedef {object} TransmitPart
 * @property {string} note
 * @property {string} why
 * @property {{label: string, value: string}[]} settings
 */

/**
 * One of a plugin's local outputs, as the hello lists it: its name, that of
 * its format, such as "beast", its label, such as "Beast", its default
 * port, and its kind: "tcp" for one that listens on its port, "udp" for
 * one that sends datagrams to its port, such as FT8 and WSPR's WSJT-X.
 * @typedef {object} LocalOutput
 * @property {string} name
 * @property {string} label
 * @property {number} port
 * @property {'tcp' | 'udp'} kind
 */

/**
 * A local output's state, in the plugins state: whether it is on, its
 * port, 0 for any free one, the port it listens on, or null while it does
 * not (an output off, its plugin off, or its port refused), the programs
 * connected to it, and why it does not listen, or null.
 * @typedef {object} OutputState
 * @property {string} name
 * @property {boolean} on
 * @property {number} port
 * @property {number | null} listening
 * @property {number} clients
 * @property {string | null} why
 */

/**
 * A plugin on the radio shown, as the plugins state gives it: `off`,
 * `running`, `waiting` or `stopped` (`why` says why for the last two),
 * its settings' values by key, the seconds of input it lost, where it
 * decodes, for a plugin that reserves its receiver or takes a channel, or
 * null (and from an engine older than the field), the input that its
 * settings choose, or null from an engine older than the field, the keys
 * of its settings that the band plan gives, none from such an engine, the
 * journal it saves, if any, why the latest stopped by itself, if one did
 * since the plugin's journal last started, its local outputs' states,
 * none from an engine older than them, and the requests to transmit
 * refused since it started, 0 from such an engine.
 * @typedef {object} PluginState
 * @property {string} id
 * @property {'off' | 'running' | 'waiting' | 'stopped'} state
 * @property {string | null} why
 * @property {Record<string, boolean | string | number>} settings
 * @property {number} lostS
 * @property {number | null} frequencyHz
 * @property {string | null} input
 * @property {{widthHz: number, rateHz: number} | null} channel  the channel of the span that its settings choose,
 *   its width and rate, null for another input, while they name no frequency, or from an engine older than the field
 * @property {PluginChannel[] | null} channels  the channels that its settings and the band plan choose, within the
 *   span or not, for a plugin that takes several, lowest first; null for another input or from an engine older than
 *   the field
 * @property {string[]} fromPlan
 * @property {SavedJournal | null} journal
 * @property {JournalStop | null} journalStopped
 * @property {OutputState[]} outputs
 * @property {number} refused
 * @property {string | null} imageProblem  why its latest image was not saved, for a plugin that gives images
 * @property {number | null} imageProblemNumber  that image's number; null from an engine that does not tell it
 * @property {DecodedRecording | null} recording  the I/Q recording it decodes, null for its radio's samples and from
 *   an engine older than the field
 * @property {SavedJournal | null} channelIq  its channel's recording, its data file, start and size, if any,
 *   its files its data file alone
 * @property {JournalStop | null} channelIqStopped  why its channel's latest recording stopped by itself, if one did
 * @property {PluginHop | null} hop  for a plugin whose reservation follows the clock, FT8 and WSPR's band hopping,
 *   where it tuned the receiver it holds, or why it cannot reserve one; null for any other or from an engine older
 *   than the field
 * @property {PluginReservation | null} reservation  for a plugin whose reservation follows the band plan's frequencies,
 *   LoRa's, where it tunes a receiver; null for any other or from an engine older than the field
 */

/**
 * Where a plugin whose reservation follows the band plan's frequencies
 * (plugins.md, Where LoRa stands) tuned the receiver it holds, or would
 * tune one: its label, "433 MHz", and the channels that it is to hold, or
 * `why` its settings and the plan give it none; and, by a choice's key,
 * the options that they leave to it, or, by a box's key, none for one that
 * they leave without a use, which the settings hide.
 * @typedef {object} PluginReservation
 * @property {string | null} label
 * @property {number[]} frequenciesHz
 * @property {string | null} why
 * @property {Record<string, string[]>} offered
 */

/**
 * Where a plugin that hops (plugins.md, FT8 and WSPR's band hopping) tunes
 * the receiver it holds, each place by its label, "20 m": the one in use,
 * the next with its slots' start, the one skipped while it is due, and
 * why; all null while it holds none, `reserveWhy` then saying why its
 * settings give it none to reserve, if they do not.
 * @typedef {object} PluginHop
 * @property {string | null} band
 * @property {string | null} next
 * @property {number | null} nextS  Unix time
 * @property {string | null} skipped
 * @property {string | null} why
 * @property {string | null} reserveWhy
 */

/**
 * One of the channels that a plugin takes at once, FT8 and WSPR's: its
 * centre, its filter's passband, its rate, what the plugin knows it by,
 * such as "WSPR", and how many of those decoded at once it counts for, 1
 * from an engine older than the field.
 * @typedef {object} PluginChannel
 * @property {number} frequencyHz
 * @property {number} widthHz
 * @property {number} rateHz
 * @property {string} label
 * @property {number} cost
 */

/**
 * The I/Q recording that a plugin decodes: its file's name, its length in
 * seconds, the share read, from 0 to 1, and whether it was read whole.
 * @typedef {object} DecodedRecording
 * @property {string} name
 * @property {number} seconds
 * @property {number} read
 * @property {boolean} ended
 */

/**
 * Why a plugin's journal stopped by itself: "plugin", its plugin stopped
 * on an error, "source", the simulated band was chosen, "space" or "disk",
 * with what went wrong with the disk.
 * @typedef {object} JournalStop
 * @property {string} reason
 * @property {string} detail
 */

/**
 * A plugin's journal that its radio saves: its file, null until its first
 * frame, when it started, in Unix time, its size, all its files together,
 * and its files, a journal in parts, FT8 and WSPR's, a file per part, each
 * made at its first line.
 * @typedef {object} SavedJournal
 * @property {string | null} file
 * @property {number} startedS
 * @property {number} bytes
 * @property {string[]} files
 */

/**
 * The plugins state: each plugin on the radio shown, in the hello's order,
 * and the one that holds its receiver, or null.
 * @typedef {object} PluginsState
 * @property {PluginState[]} plugins
 * @property {string | null} holder
 */

/**
 * One of a plugin's entities, such as an aircraft: its key, when the
 * samples that first and last told of it were read, in seconds since 1970,
 * how many blocks told of it, and its fields, the plugin's own.
 * @typedef {object} PluginEntity
 * @property {string} key
 * @property {number} firstS
 * @property {number} lastS
 * @property {number} news
 * @property {Record<string, unknown>} fields
 */

/**
 * One of a plugin's messages: its sequence from the plugin's start, when
 * its samples were read, and its fields.
 * @typedef {object} PluginMessage
 * @property {number} sequence
 * @property {number} timeS
 * @property {Record<string, unknown>} fields
 */

/**
 * One of the images that ended that a plugin keeps, such as SSTV's
 * (docs/design/protocol.md, protocol 9): its number from the plugin's
 * start, its key, the same as while it was received, when its first row's samples were read, its label, such as its
 * mode, its size, its fields, the plugin's own, its PNG file's size, which
 * the `plugin_image` message gives, and whether it was saved; an image seen
 * several ways, a Meteor-M pass, also its views' names, the first the one
 * that its size and bytes describe, and each view's bytes, both empty for
 * an image of one view; one with an overlay, a Meteor-M pass's coastlines
 * and borders, its PNG file's size.
 * @typedef {object} PluginImage
 * @property {number} number
 * @property {string} key  empty from an engine older than it
 * @property {number} startedS
 * @property {string} label
 * @property {number} width
 * @property {number} height
 * @property {Record<string, unknown>} fields
 * @property {number} bytes
 * @property {boolean} saved
 * @property {string[]} views
 * @property {number[]} viewsBytes
 * @property {number} overlayBytes  its overlay's PNG file's size, the view `overlay`, 0 without one
 * @property {number} thumbnailBytes  its thumbnail's, the view `thumbnail`: the engine then gives its files by HTTP
 *   (imagefiles.js), 0 for a small image, or from an engine older than them
 * @property {boolean} placed  whether it has a mesh, which the view `mesh` gives alone; false from an older engine
 */

/**
 * A plugin's results, as the engine sends them to the interfaces that
 * follow them: every entity, and the messages, all of them with `reset`,
 * which replaces those kept, else those since the previous results; for a
 * plugin that gives images, every image that ended that it keeps, the
 * newest first, else null.
 * @typedef {object} PluginResults
 * @property {string} id
 * @property {boolean} reset
 * @property {PluginEntity[]} entities
 * @property {PluginMessage[]} messages
 * @property {PluginImage[] | null} images
 * @property {{count: number, of: number} | null} dropped  the messages that their own check made it drop since it
 *   started, of those checked, the pagers' FLEX ones; null while it dropped none, for any other plugin and from an
 *   engine older than the field
 */

/**
 * The image that a plugin receives, as the `plugin_live` message gives it:
 * its key, which changes with each image, its start, label, size and
 * fields, the rows received so far, and the pixels of the rows from
 * `firstRow` to `rows`, RGB, or grey when `grey` says so, 8 bits a colour,
 * row after row.
 * @typedef {object} LiveRows
 * @property {string} key
 * @property {number} startedS
 * @property {string} label
 * @property {number} width
 * @property {number} height
 * @property {number} rows
 * @property {number} firstRow
 * @property {Record<string, unknown>} fields
 * @property {boolean} grey
 * @property {Uint8Array} pixels
 */

/**
 * What a plugin that gives images shows as it decodes (the `plugin_live`
 * message): its fields, the plugin's own, such as SSTV's tuning spectrum,
 * and the image being received, or null.
 * @typedef {object} PluginLive
 * @property {string} id
 * @property {Record<string, unknown>} fields
 * @property {LiveRows | null} image
 */

/**
 * One of a plugin's images, its PNG file, which this interface asked for
 * (the `plugin_image` message), and the view asked for, or null for its
 * first, with its mesh, where an image placed on the Earth lies, or null;
 * for the view `mesh`, its mesh alone, without a file.
 * @typedef {object} PluginImageFile
 * @property {string} id
 * @property {number} number
 * @property {string | null} view
 * @property {Uint8Array<ArrayBuffer> | null} png
 * @property {ImageMesh | null} mesh
 */

/**
 * Where an image's pixels lie on the Earth: a grid of its pixels, at
 * `rows` and `columns`, each growing from its first to its last, and
 * each point's latitude and longitude in degrees, row after row, NaN
 * where it shows no ground.
 * @typedef {object} ImageMesh
 * @property {number[]} rows
 * @property {number[]} columns
 * @property {Float64Array} latitude
 * @property {Float64Array} longitude
 */

/** An image's mesh's points at most, as the engine's (core.py's MESH_POINTS_MAX). */
const MESH_POINTS_MAX = 4096;

/**
 * A category that bookmarks are sorted into, one level deep. Its id lasts
 * as long as the engine runs.
 * @typedef {object} BookmarkCategory
 * @property {number} id
 * @property {string} name
 */

/**
 * Fields of a bookmark to set; the others stay as they are.
 * @typedef {object} BookmarkFields
 * @property {number} [frequencyHz]
 * @property {string} [name]
 * @property {string} [mode]
 * @property {boolean} [scan]
 * @property {number | null} [category]  a category's id, or null
 */

/**
 * The engine's scanners, shared by every interface: signal detection, the
 * memory scan and the range scan (the protocol's sweep).
 * @typedef {object} ScannerState
 * @property {boolean} detection    the engine looks for signals in its spectra
 * @property {number} thresholdDb   how far above the local noise a signal rises
 * @property {number[]} ignoredHz   frequencies whose signals are not listed, lowest first
 * @property {number} resumeS
 *   how long the memory scan and the range scan wait, once the squelch closed, before they watch again
 * @property {number | null} listenS
 *   how long the range scan listens to a signal, at most; null with an older engine
 * @property {string | null} scan
 *   the scan that runs: "memory", "sweep", the range scan, "signals" with an older engine, or null
 * @property {string | null} stopped
 *   why the latest scan stopped: "tuned", "source", "bookmarks", "range", "detection", "done" or "start"; null when an
 *   interface stopped it, or none ran
 * @property {string | null} stoppedScan  the scan that `stopped` is about: "memory", "sweep" or "signals", or null
 * @property {MemoryScanState} memory
 * @property {SweepState | null} sweep  null with an engine older than the sweep
 * @property {SignalScanState | null} signals
 *   the range scan's listening; null with an engine older than the signals scan
 */

/**
 * The memory scan's state.
 * @typedef {object} MemoryScanState
 * @property {number[]} watched     the ticked bookmarks it watches, those within the receiver's reach, by id
 * @property {number | null} windows  how many windows of the receiver they take; null with an older engine
 * @property {number | null} window   the window the receiver is asked for, from 0; null while it does not run
 * @property {string | null} state  "watching", "checking", "listening" or "waiting"; null while it does not run
 * @property {number | null} bookmarkId  the bookmark tuned to, null while watching
 */

/**
 * The range scan's settings and progress: the protocol's sweep.
 * @typedef {object} SweepState
 * @property {number} lowHz        the range it sweeps, from this frequency
 * @property {number} highHz       to this one
 * @property {number} windowS      the time per window
 * @property {boolean | null} listen
 *   whether it stops to listen to each signal it finds; null with an engine older than listening, which
 *   neither listens nor counts its passes
 * @property {number | null} passes  the passes set, from 1 to 99; null for endless, or with an older engine
 * @property {number | null} windows  how many windows the range takes; null while it does not run
 * @property {number | null} window   the window the receiver is asked for, from 0
 * @property {number | null} passesDone   the passes done
 * @property {number | null} passesSet
 *   the passes set of the scan that runs, which may differ from the setting; null for endless, or while
 *   it does not run
 */

/**
 * The range scan's listening: the signals scan's progress with an older engine.
 * @typedef {object} SignalScanState
 * @property {string | null} state  "watching", "checking", "listening" or "waiting"; null while it does not run
 * @property {number | null} frequencyHz  the channel tuned to, as the signals show on it; null while watching
 */

/**
 * Scanner settings to change; the others stay as they are.
 * @typedef {object} ScannerChanges
 * @property {boolean} [detection]
 * @property {number} [thresholdDb]
 * @property {number} [resumeS]
 * @property {number} [listenS]
 * @property {number} [sweepLowHz]
 * @property {number} [sweepHighHz]
 * @property {number} [sweepWindowS]
 * @property {boolean} [sweepListen]
 * @property {number | null} [sweepPasses]  null for endless
 */

/**
 * A signal the engine found while it runs.
 * @typedef {object} Peak
 * @property {number} frequencyHz   its centre of power
 * @property {number} channelHz
 *   the frequency it shows on: its band plan channel, or its frequency to the 100 Hz; with an older engine, its frequency
 * @property {number} widthHz
 * @property {number} marginDb      its highest bin above the local noise, when last found
 * @property {boolean} active       found within the last 1.5 s
 * @property {number} ageS          seconds since it was last found, when the engine sent the list
 */

/**
 * A channel where the engine found signals, which it keeps across restarts.
 * Times are seconds since 1970, UTC.
 * @typedef {object} Observation
 * @property {number} frequencyHz
 * @property {number} channelHz      the frequency it shows on, as a signal's (Peak)
 * @property {number} firstS          when first found
 * @property {number} lastS           when last found
 * @property {number} transmissions
 * @property {number} activeS         how long it was active, its transmissions together
 * @property {number} marginDb        its highest margin above the local noise
 * @property {number[]} hours
 *   how many of its transmissions began in each hour of the day, from 0 h, on the engine's computer
 */

/**
 * A range scan the engine keeps under its name, with what it found. Times
 * are seconds since 1970, UTC.
 * @typedef {object} KeptScan
 * @property {number} id
 * @property {string} name
 * @property {number} startS
 * @property {number | null} endS       null while it runs
 * @property {number} lowHz            its range, from this frequency
 * @property {number} highHz           to this one
 * @property {boolean} listen          whether it stopped to listen
 * @property {number | null} passesSet  null for endless
 * @property {number} passes           the passes done
 * @property {string | null} ended
 *   why it ended: "stopped", "tuned", "source", "range", "detection", "done", "closed" or "interrupted"; null while
 *   it runs
 * @property {number} channels         how many channels it found
 */

/**
 * A channel a kept scan found. Times are seconds since 1970, UTC.
 * @typedef {object} KeptChannel
 * @property {number} frequencyHz   as the lists show it
 * @property {number} firstS
 * @property {number} lastS
 * @property {number} searches      how many searches found it
 * @property {number} marginDb      its highest margin above the local noise
 * @property {number} openS         how long the squelch stayed open there while the scan listened
 */

/**
 * A kept scan with its channels, in frequency order.
 * @typedef {object} KeptScanChannels
 * @property {KeptScan} scan
 * @property {KeptChannel[]} channels
 */

/**
 * An interface's own settings, by name, which the engine keeps for the next
 * interfaces: numbers, true or false, short texts or null.
 * @typedef {Record<string, number | boolean | string | null>} Preferences
 */

/**
 * An audio recording that runs.
 * @typedef {object} RunningRecording
 * @property {string | null} file       its file, once made: the first audio makes it
 * @property {number} startedS          when it started, in Unix time
 * @property {number} frequencyHz       the VFO's frequency when it started
 * @property {string} mode              the mode when it started
 * @property {number | null} rateHz     the audio rate, once the first audio came
 * @property {number} seconds           its length so far, to the tenth
 * @property {number} bytes             its file's size so far
 */

/**
 * An I/Q recording that runs.
 * @typedef {object} RunningIqRecording
 * @property {string | null} file       its data file, once made: the first samples make it
 * @property {number} startedS          when it started, in Unix time
 * @property {number} frequencyHz       the receiver's centre frequency when it started
 * @property {number} rateHz            the receiver's sample rate, which stays the same
 * @property {number} seconds           its length so far, to the tenth
 * @property {number} bytes             its data's size so far
 */

/**
 * Why the latest recording stopped by itself.
 * @typedef {object} RecordingStop
 * @property {string} kind      "audio" or "iq"
 * @property {string} reason    "rate", "source", "sample_rate", "receiver", "converter", "space", "full" or "disk"
 * @property {string} detail    what went wrong with the disk, or ""
 */

/**
 * The engine's recordings, shared by every interface.
 * @typedef {object} RecordingState
 * @property {RunningRecording | null} audio  the audio recording that runs, if one does
 * @property {RunningIqRecording | null} iq   the I/Q recording that runs, if one does
 * @property {RecordingStop | null} stopped
 *   why the latest recording stopped by itself, until one of its kind starts; null when an interface stopped
 *   it, or none ran
 * @property {string | null} folder
 *   where the recordings go, "~" standing for the home folder; null on a device that remote access serves,
 *   or when the engine does not record
 * @property {string | null} defaultFolder  where they go unless another folder was chosen; null as `folder`
 */

/**
 * A recording in the recordings folder.
 * @typedef {object} RecordingFile
 * @property {string} name            its file, which Download and Delete take: an I/Q recording's data file
 * @property {string} kind            "audio", "iq", "journal" or "image", a plugin's PNG
 * @property {number} startedS        when it started, in Unix time, as its name tells
 * @property {number | null} frequencyHz
 *   the VFO's frequency when it started, or the receiver's centre for I/Q; null for a journal or an image
 * @property {string} mode            the mode when it started, "I/Q", or a journal's or an image's plugin's id
 * @property {number | null} rateHz   an I/Q recording's sample rate; null for audio
 * @property {string | null} meta     an I/Q recording's metadata file; null for audio, or when it is missing
 * @property {number | null} bytes    its size, with an I/Q recording's metadata; null when it cannot be read
 * @property {number | null} seconds  its length, to the tenth; null when it cannot be read
 * @property {boolean} running        a recording that runs, which is neither downloaded nor deleted
 */

/**
 * The recordings folder's recordings, which the engine sends to the
 * interface that asks.
 * @typedef {object} RecordingList
 * @property {RecordingFile[]} files    the latest, the newest first
 * @property {number} more              how many older ones the folder holds besides
 * @property {number | null} freeBytes  the space free on the folder's disk; null when unknown
 * @property {string} problem           why the folder could not be read, or ""
 */

/**
 * Where the engine saves the settings and bookmarks.
 * @typedef {object} StorageState
 * @property {string | null} directory  the settings folder; null: nothing is saved
 * @property {boolean} saving           changes reach the disk
 * @property {string} problem           what went wrong with the files, or ""
 */

/**
 * What the engine's update check found.
 * @typedef {'idle' | 'checking' | 'current' | 'available' | 'installed' | 'failed' | 'unavailable'} UpdateStatus
 */

/**
 * @typedef {object} UpdateState
 * @property {UpdateStatus} status
 * @property {string} version         the Radiolack that runs
 * @property {string | null} latest   the newer version: in the repository (available) or installed (installed)
 * @property {string} detail          why the check failed or is unavailable, or ""
 * @property {boolean} checkAtStart   the engine checks when it starts
 */

/**
 * A problem report, which the engine sends to the interface that asks, for
 * its user to share or not.
 * @typedef {object} ProblemReport
 * @property {string} text      the report, in plain text
 * @property {string} issueUrl  GitHub's page for a new issue, with the report as its description
 */

/**
 * The measure of the carrier at the VFO, which the engine sends to the
 * interface that asks: its frequency on the air, to the tenth of a hertz,
 * or why there is none.
 * @typedef {object} CarrierMeasure
 * @property {number | null} id           the request's id, which this interface gave
 * @property {number | null} frequencyHz  null: no frequency, see `reason`
 * @property {number | null} marginDb     how far the line stands above the median of the filter's bins;
 *                                        null when nothing was measured, or no line stands out
 * @property {string | null} reason       null with a frequency; "silent", "no_signal", "several",
 *                                        "unstable", or one this interface does not know
 */

/**
 * What a check of the rtl-sdr driver found, which the engine sends to the
 * interface that asks: which of the driver's computations an R820T's or
 * R828D's PLL follows, or why it names none.
 * @typedef {object} DriverCheck
 * @property {number | null} id         the request's id, which this interface gave
 * @property {string | null} driverPll  "truncating" or "rounding", now set; null: none found, see `reason`
 * @property {string | null} previous   the computation set when the check began; null for a source without one
 * @property {string | null} reason     null with a computation; why none otherwise, such as "lost" or "scan",
 *                                      or one this interface does not know
 */

/**
 * What the automatic calibration measured at a station.
 * @typedef {object} CalibrationResult
 * @property {number} frequencyHz        the station's
 * @property {number | null} carrierHz   the carrier on the air, to the tenth of a hertz; null: see `reason`
 * @property {number | null} marginDb    as in the carrier's measure
 * @property {number | null} ppm         the correction that brings the carrier to the station; null without one
 * @property {boolean} agrees            among those the proposal comes from
 * @property {string | null} reason      null with a carrier; the carrier's measure's reasons, or "refused"
 */

/**
 * The automatic calibration, which the engine sends every interface: the
 * one that runs, or the latest.
 * @typedef {object} CalibrationState
 * @property {boolean} running
 * @property {number[]} stations             in Hz, in the order measured; empty before the first
 * @property {CalibrationResult[]} results   in the order of `stations`, so far
 * @property {{ppm: number, stations: number} | null} proposal  once it ended with "done" or "stopped"
 * @property {string | null} reason          why it proposes nothing: "none", "weak", "disagree" or "range"
 * @property {string | null} ended           why it ended, such as "done" or "stopped"; null while it runs
 */

/**
 * A device paired with remote access.
 * @typedef {object} RemoteDevice
 * @property {string} id            names it in forget requests
 * @property {string} label         such as "iPhone · Safari"
 * @property {number} pairedS       when it was paired, in Unix time
 * @property {number} seenS         when it was last used, in Unix time, to the hour
 * @property {boolean} connected    it has a stream open
 */

/**
 * Remote access: other devices on the local network reach Radiolack over
 * HTTPS with an access code. This computer's interfaces only.
 * @typedef {object} RemoteState
 * @property {boolean} on
 * @property {number} port              where it listens, or will
 * @property {string[]} urls            what a device opens, by name then by address; empty while off
 * @property {string | null} code       the access code, while on
 * @property {boolean} blocked          too many wrong codes: the code works again once renewed
 * @property {RemoteDevice[]} devices   paired, in the order they were
 * @property {string | null} fingerprint  SHA-256 of the certificate devices install; null before the first turn-on
 * @property {string} problem           why it could not turn on, or ""
 */

/**
 * A SoapySDR device that the engine lists: one its search found, or the
 * device in use.
 * @typedef {object} SoapyDevice
 * @property {string} driver    such as "hackrf"
 * @property {string} serial    its serial number; "" when its module gives none
 * @property {string} label     as its module names it
 * @property {boolean} inUse    the source in use reads it
 */

/**
 * The engine's search for SoapySDR devices: "never" (none yet), "searching",
 * "done", "failed" (a driver's search failed: see `detail`) or
 * "unavailable" (the SoapySDR module is missing: see `detail`).
 * @typedef {'never' | 'searching' | 'done' | 'failed' | 'unavailable'} DeviceSearchStatus
 */

/**
 * The SoapySDR devices: what the engine's search found, and the device in
 * use, first.
 * @typedef {object} DevicesState
 * @property {DeviceSearchStatus} search
 * @property {string} detail            why a search failed or cannot run, or ""
 * @property {string[]} drivers         the drivers the engine searches, one at a time
 * @property {SoapyDevice[]} devices
 * @property {boolean} chosen           a device was chosen before: the Receiver list's "soapy" opens it again
 * @property {string | null} args       the device arguments in use; null without a SoapySDR device in use,
 *                                      and on a device that remote access serves
 */

/**
 * An RTL-SDR receiver plugged into this computer, as the engine read it
 * from sysfs without opening it, or the one that the source in use reads.
 * @typedef {object} RtlDevice
 * @property {string | null} device  what opens it, its serial number; null without one, when it
 *                                   cannot be chosen; for a receiver in use not found, as it was opened
 * @property {string} name           its product's name, or librtlsdr's for its IDs; "" when not found
 * @property {string} manufacturer   "" when it gives none
 * @property {string[]} drivers      the kernel drivers bound to it, such as "usbfs" (a program holds it)
 * @property {boolean} shared        another receiver listed has the same serial number
 * @property {boolean} readsAsIndex  rtl_tcp would read `device` as an index among those listed
 * @property {boolean} inUse         the source in use reads it
 * @property {number | null} radio   the radio that reads it, this interface's or another; null from an
 *                                   engine older than several radios, or when none does
 * @property {boolean} found         false for the receiver in use when the list does not hold it
 */

/**
 * One of the engine's radios, each reading a receiver of its own.
 * @typedef {object} Radio
 * @property {number} id
 * @property {string} kind               its source's kind
 * @property {string | null} device      the receiver it reads: an RTL-SDR's index or serial number, an rtl_tcp
 *                                       server's address, a SoapySDR device's driver and serial number; null
 *                                       for the simulated band
 * @property {string | null} tuner
 * @property {string} status             its source state's
 * @property {string | null} scan        the scan that runs on it, as the scanner state's
 * @property {string[]} recording        what it records: "audio", "iq", both or neither
 * @property {number | null} centreHz    its source's centre frequency; null from an older engine
 * @property {string[]} plugins          the plugins that run or wait on it, by id; none from an older engine
 * @property {string | null} reserved    the plugin that holds its receiver, by id, or null
 * @property {RadioPass | null} pass      the satellite's pass that holds its receiver, or null
 */

/**
 * A satellite's pass that holds a radio's receiver (the schedule).
 * @typedef {object} RadioPass
 * @property {number} number
 * @property {string} name
 * @property {number} riseS
 * @property {number} setS
 * @property {boolean} byHand   Meteor-M reserved it by hand for a pass under way, rather than the scheduler
 */

/**
 * The engine's radios, and the one this interface shows.
 * @typedef {object} RadiosState
 * @property {Radio[]} radios   the first first
 * @property {number} shown     the id of the radio this interface shows
 * @property {number} max       the most radios the engine runs at once
 * @property {Record<string, string>} names  the names given to the devices, by radios.js radioKey's key
 * @property {boolean} naming    the engine keeps devices' names: an older engine's message has none
 */

/**
 * The RTL-SDR receivers plugged in, as the engine answered this interface.
 * @typedef {object} RtlDevicesState
 * @property {'sysfs' | 'unavailable'} listing  "unavailable" where the engine cannot list them
 * @property {RtlDevice[]} devices
 */

/**
 * @typedef {'source' | 'demod' | 'audio' | 'fine' | 'bookmark' | 'scanner' | 'observations' | 'scans'
 *   | 'preferences' | 'recording' | 'recordings' | 'update' | 'remote' | 'report' | 'carrier' | 'devices'
 *   | 'calibration' | 'rtl_devices' | 'radio' | 'plugin' | 'antenna_position' | 'map_tiles' | 'follow'
 *   | 'satellite' | 'satellite_elements' | 'drm' | 'entity_names' | 'schedule' | 'lora_keys'} Command
 */

/**
 * "streaming" while samples arrive; "connecting", "waiting" (to retry, see
 * `detail`) and "idle" (no interface listened) while they do not.
 * @typedef {'connecting' | 'streaming' | 'waiting' | 'idle'} SourceStatus
 */

/**
 * @typedef {'address' | 'hf_input' | 'converter_lo_hz' | 'converter' | 'centre_hz' | 'sample_rate_hz' | 'gain_db'
 *   | 'stage_gains_db' | 'antenna' | 'ppm' | 'device_settings' | 'driver_pll' | 'rtl_agc' | 'bias_tee'
 *   | 'dc_removal'} Setting
 */

/**
 * One of a SoapySDR device's several gain stages, under the device's name.
 * @typedef {object} GainStage
 * @property {string} name
 * @property {number[]} gainsDb   the gains it offers, lowest first
 */

/**
 * A SoapySDR device's value of one of its settings.
 * @typedef {boolean | number | string} DeviceValue
 */

/**
 * One of a SoapySDR device's settings, as the device describes it: a box,
 * a choice among options, or a number within a range. Its texts are the
 * device's, shown as text.
 * @typedef {object} DeviceSetting
 * @property {string} key
 * @property {string} name
 * @property {string} description
 * @property {'bool' | 'choice' | 'number'} type
 * @property {{ value: string, name: string }[]} options    a choice's
 * @property {[number, number, number] | null} range         a number's lowest, highest and step (0: any)
 * @property {boolean} integer                               a number in whole units
 */

/**
 * The engine's source: what it is, whether samples arrive, and the settings
 * asked of the receiver, with the engine's own DC removal. Frames carry the
 * setting they were taken with.
 * @typedef {object} SourceState
 * @property {string} kind              such as "synthetic", "rtl_sdr", "rtl_tcp" or "soapy"
 * @property {SourceStatus} status
 * @property {string} detail            why the source waits, or ""
 * @property {string | null} address    of a network source, as host:port
 * @property {string | null} tuner      name of the receiver's tuner, or a SoapySDR device's hardware, once known
 * @property {string | null} driver     a SoapySDR device's driver, such as "sdrplay"; null: another source
 * @property {number} centreHz         the centre frequency asked
 * @property {number} centreInUseHz    where the receiver sits on the air for it, which labels the frames: an
 *                                      R820T's or R828D's tuner is placed on its grid, up to 56.25 kHz away
 * @property {number} rateHz
 * @property {number[]} sampleRatesHz   the sample rates the Receiver menu offers, lowest first; empty: its own
 * @property {number | null} gainDb     null: automatic gain, or no gain setting
 * @property {boolean} automaticGain    the receiver has automatic gain: false for a SoapySDR device without
 *                                      it, true otherwise, and for an engine that does not tell
 * @property {number | null} ppm        frequency correction, parts per million to the hundredth; null: none
 * @property {boolean} dcRemoval        the engine takes a constant offset off the samples
 * @property {number[]} gainsDb         manual gains the tuner offers, lowest first; a SoapySDR device's overall gains
 * @property {GainStage[]} gainStages   a SoapySDR device's several gain stages; empty: one or none
 * @property {Record<string, number>} stageGainsDb  each stage's gain, by name
 * @property {string | null} antenna    a SoapySDR device's antenna socket in use
 * @property {string[]} antennas        its sockets, when it has several; empty otherwise
 * @property {Record<string, DeviceValue>} deviceSettings  a SoapySDR device's settings' values, by key
 * @property {DeviceSetting[]} deviceSettingInfo           those settings, as the device describes them
 * @property {string | null} deviceRefusal what the device refused last, until the next change
 * @property {[number, number]} rangeHz centre frequencies the source takes
 * @property {string | null} hfInput    what an RTL-SDR uses for shortwave: "none", "q", "i" or "tuner";
 *                                      null: a source without it
 * @property {string[]} hfInputs        the values of hfInput the receiver offers
 * @property {boolean} direct           the receiver samples directly, without its tuner
 * @property {boolean | null} rtlAgc    the RTL2832's AGC while sampling directly; null: a source without it
 * @property {boolean | null} biasTee   antenna power, 4.5 V on the antenna socket; null: a source without it
 * @property {string | null} converter  in front of the receiver: "none", "up", "down" or "down_inverted";
 *                                      null: a source without it, or one this interface does not know
 * @property {number | null} converterLoHz the converter's oscillator, whole Hz; null: a source without it
 * @property {string | null} driverPll  how the receiver's driver computes an R820T's or R828D's PLL:
 *                                      "unknown", "truncating" or "rounding"; null: a source without it
 * @property {Setting[]} settable       settings an interface may change
 * @property {string[]} kinds           kinds of source the engine may switch to; empty: it reads one only
 */

/**
 * Changes to ask of the engine; the others stay as they are.
 * @typedef {object} SourceChanges
 * @property {string} [kind]            another kind of source, among SourceState.kinds, asked alone
 * @property {string} [address]         of an rtl_tcp server: HOST, PORT or HOST:PORT
 * @property {number} [centreHz]
 * @property {number} [rateHz]
 * @property {number | null} [gainDb]   null: automatic gain
 * @property {Record<string, number>} [stageGainsDb]   some stages' gains, by name
 * @property {string} [antenna]         one of SourceState.antennas
 * @property {Record<string, DeviceValue>} [deviceSettings]  some of the device's settings, by key
 * @property {number} [ppm]             from -100 to 100, to the hundredth
 * @property {string} [hfInput]         one of SourceState.hfInputs
 * @property {boolean} [rtlAgc]
 * @property {boolean} [biasTee]
 * @property {string} [converter]       one of "none", "up", "down" and "down_inverted"
 * @property {number} [converterLoHz]   whole Hz, above 0 and at most 100 GHz
 * @property {string} [driverPll]       one of "unknown", "truncating" and "rounding"
 * @property {boolean} [dcRemoval]
 */

/**
 * "connecting" before the first answer, "open" once the engine greeted the
 * interface, "waiting" while it retries after a disconnection,
 * "remote-off" while it retries after the computer turned remote access
 * off, "unpaired" once the computer no longer knows this device, which must
 * pair again (the stream then stops), and "incompatible" when the engine
 * speaks another protocol version.
 * @typedef {'connecting' | 'open' | 'waiting' | 'remote-off' | 'unpaired' | 'incompatible'} StreamState
 */

/**
 * @typedef {object} StreamHandlers
 * @property {(frame: SpectrumFrame) => void} onFrame
 * @property {(frame: AudioFrame) => void} onAudio     while this interface asks for audio
 * @property {(frame: FineFrame) => void} [onFine]
 *   about ten a second while this interface asks for the fine spectrum
 * @property {(source: SourceState) => void} onSource  sent first, then at every change
 * @property {(demod: DemodState) => void} onDemod     sent next, then at every change this interface has not overtaken
 * @property {(bookmarks: Bookmark[], categories: BookmarkCategory[] | null) => void} onBookmarks
 *   sent next, then at every change: the bookmarks in frequency order, and
 *   their categories by name, or null from an engine without categories
 * @property {(plan: string) => void} [onBandPlan]
 *   the band plan in use, one of `bandPlans`: sent next, then at every change
 * @property {(position: AntennaPosition | null) => void} [onAntennaPosition]
 *   the antenna's position, or null when none is set: sent next, then at every change
 * @property {(keys: LoraKeys) => void} [onLoraKeys]
 *   the keys typed for LoRa, by name and kind: sent next, then at every change
 * @property {(names: Record<string, string>) => void} [onEntityNames]
 *   the names that the user gave the plugins' entities, each by its plugin's
 *   id and its name's key, "ism:Nexus-TH ch 3": sent next, then at every change
 * @property {(tiles: MapTiles) => void} [onMapTiles]
 *   the maps' backgrounds: sent next, then at every change
 * @property {(scanner: ScannerState) => void} onScanner    sent next, then at every change
 * @property {(peaks: Peak[]) => void} onPeaks
 *   sent next, then when the list changes, at most about once a second: active signals first, strongest first
 * @property {(observations: Observation[]) => void} onObservations
 *   sent when this interface asks for them, or cleared some: the latest found first
 * @property {(scans: KeptScan[]) => void} [onScans]
 *   the kept scans, the latest first: sent next, then when they change, at most every 10 s while one runs
 * @property {(scan: KeptScanChannels) => void} [onScan]  a kept scan's channels, when this interface asks
 * @property {(values: Preferences) => void} onPreferences
 *   sent next, once per connection: the latest saved for this computer's interfaces, or for this device
 * @property {(recording: RecordingState) => void} onRecording
 *   sent next, then at every change, and every second while a recording runs
 * @property {(recordings: RecordingList) => void} onRecordings
 *   sent when this interface asks for them, or deleted one
 * @property {(storage: StorageState) => void} onStorage    sent next, then at every change
 * @property {(update: UpdateState) => void} onUpdate       sent next, then at every change
 * @property {(remote: RemoteState) => void} onRemote       sent next, then at every change
 * @property {(devices: DevicesState) => void} [onDevices]
 *   with sources that open SoapySDR devices: sent after the recording state, then at every change
 * @property {(devices: RtlDevicesState) => void} [onRtlDevices]
 *   the RTL-SDR receivers plugged in: sent when this interface asks for them, or chose one
 * @property {(radios: RadiosState) => void} [onRadios]
 *   from an engine with several radios: sent after the other states, then at every change
 * @property {(plugins: PluginsState) => void} [onPlugins]
 *   from an engine that offers plugins: the radio shown's, sent with its states, then at every change
 * @property {(results: PluginResults) => void} [onPluginResults]
 *   a plugin's results on the radio shown: every plugin's, which the stream follows itself, at once and
 *   then at most once a second while they change
 * @property {(live: PluginLive) => void} [onPluginLive]
 *   what a plugin that gives images shows, with its results: at once, then at most four times a second
 * @property {(image: PluginImageFile) => void} [onPluginImage]
 *   one of a plugin's images, when this interface asks for it
 * @property {(report: ProblemReport) => void} onReport     sent when this interface asks for one
 * @property {(measure: CarrierMeasure) => void} onCarrier  sent when this interface asks for one
 * @property {(answer: import('./journaline.js').DrmPageAnswer) => void} [onDrmPage]
 * @property {(slide: import('./slideshow.js').DrmSlide | null, service: number) => void} [onDrmSlide]
 *   a DRM station's Journaline page: sent when this interface asks for one
 * @property {(check: DriverCheck) => void} onDriverCheck   sent when this interface asks for one
 * @property {(calibration: CalibrationState) => void} [onCalibration]
 *   sent after the kept scans by an engine that lists `calibration` among its measures, then at every change
 * @property {(follow: FollowState) => void} [onFollow]
 *   the radio shown's Follow, from an engine with the satellites' plugin: sent with its states, then at every
 *   change, ten times a second while it runs
 * @property {(satellites: SatellitesState) => void} [onSatellites]
 *   the satellites listed, from an engine that knows them: sent next, then at every change
 * @property {(schedule: ScheduleState) => void} [onSchedule]
 *   the satellites received automatically and their passes, from an engine with the scheduler: sent after remote
 *   access's state, then at every change
 * @property {(outcome: ElementsImport) => void} [onElementsImport]
 *   the outcome of an import of orbital elements that this interface asked for
 * @property {(message: string, command: Command | null) => void} onError
 *   why the engine refused a command from this interface, and which kind of command
 * @property {(state: StreamState) => void} onState
 */

/** @param {number} value */
const dbOrNull = (value) => (Number.isFinite(value) ? value : null);

/**
 * Decode a binary message. Returns null for anything but a well-formed
 * spectrum frame of a version this interface reads.
 * @param {ArrayBuffer} buffer
 * @returns {SpectrumFrame | null}
 */
export function decodeFrame(buffer) {
  if (buffer.byteLength <= HEADER_BYTES) return null;
  const header = new DataView(buffer, 0, HEADER_BYTES);
  if (header.getUint8(0) !== FRAME_KIND_SPECTRUM || header.getUint8(1) !== FRAME_VERSION) return null;
  const frame = {
    sequence: header.getUint32(4, true),
    centreHz: header.getFloat64(8, true),
    rateHz: header.getFloat64(16, true),
    dbMin: header.getFloat32(24, true),
    dbStep: header.getFloat32(28, true),
    levelDb: dbOrNull(header.getFloat32(32, true)),
    squelchDb: dbOrNull(header.getFloat32(36, true)),
    squelchOpen: (header.getUint16(2, true) & FLAG_SQUELCH_OPEN) !== 0,
    codes: new Uint8Array(buffer, HEADER_BYTES),
  };
  const valid = Number.isFinite(frame.centreHz) && Number.isFinite(frame.rateHz) && frame.rateHz > 0
    && Number.isFinite(frame.dbMin) && Number.isFinite(frame.dbStep) && frame.dbStep > 0;
  return valid ? frame : null;
}

/**
 * Decode a binary message. Returns null for anything but a well-formed fine
 * frame of a version this interface reads.
 * @param {ArrayBuffer} buffer
 * @returns {FineFrame | null}
 */
export function decodeFine(buffer) {
  if (buffer.byteLength <= HEADER_BYTES) return null;
  const header = new DataView(buffer, 0, HEADER_BYTES);
  if (header.getUint8(0) !== FRAME_KIND_FINE || header.getUint8(1) !== FINE_VERSION) return null;
  const frame = {
    sequence: header.getUint32(4, true),
    centreHz: header.getFloat64(8, true),
    widthHz: header.getFloat64(16, true),
    dbMin: header.getFloat32(24, true),
    dbStep: header.getFloat32(28, true),
    codes: new Uint8Array(buffer, HEADER_BYTES),
  };
  const valid = Number.isFinite(frame.centreHz) && Number.isFinite(frame.widthHz) && frame.widthHz > 0
    && Number.isFinite(frame.dbMin) && Number.isFinite(frame.dbStep) && frame.dbStep > 0;
  return valid ? frame : null;
}

/**
 * Decode a binary message. Returns null for anything but a well-formed
 * audio frame of a version this interface reads.
 * @param {ArrayBuffer} buffer
 * @returns {AudioFrame | null}
 */
export function decodeAudio(buffer) {
  if (buffer.byteLength < AUDIO_HEADER_BYTES || (buffer.byteLength - AUDIO_HEADER_BYTES) % 2) return null;
  const header = new DataView(buffer, 0, AUDIO_HEADER_BYTES);
  if (header.getUint8(0) !== FRAME_KIND_AUDIO || header.getUint8(1) !== AUDIO_VERSION) return null;
  const rateHz = header.getFloat64(8, true);
  if (!(Number.isFinite(rateHz) && rateHz > 0)) return null;
  return { position: header.getUint32(4, true), rateHz, pcm: buffer.slice(AUDIO_HEADER_BYTES) };
}

/**
 * Decode a demodulation state message. Returns null when a field is missing
 * or malformed.
 * @param {any} message  a parsed JSON message of type "demod"
 * @returns {(DemodState & { acknowledged: number }) | null}
 */
export function decodeDemod(message) {
  /** @param {unknown} value */
  const finite = (value) => typeof value === 'number' && Number.isFinite(value);
  /** @param {unknown} value */
  const names = (value) => Array.isArray(value) && value.every((name) => typeof name === 'string');
  const m = message;
  const valid = finite(m.frequency_hz) && names(m.modes) && m.modes.includes(m.mode)
    && finite(m.bandwidth_hz) && m.bandwidth_hz > 0 && finite(m.squelch_db) && typeof m.squelch_auto === 'boolean'
    && names(m.audio_modes) && Number.isSafeInteger(m.acknowledged) && m.acknowledged >= 0;
  if (!valid) return null;
  return {
    frequencyHz: m.frequency_hz,
    mode: m.mode,
    bandwidthHz: m.bandwidth_hz,
    squelchDb: m.squelch_db,
    squelchAuto: m.squelch_auto,
    modes: m.modes.slice(),
    audioModes: m.audio_modes.slice(),
    samLocked: typeof m.sam_locked === 'boolean' ? m.sam_locked : null,
    notch: typeof m.notch === 'boolean' ? m.notch : null,
    notchLines: Number.isSafeInteger(m.notch_lines) && m.notch_lines >= 0 ? m.notch_lines : null,
    blanker: typeof m.blanker === 'boolean' ? m.blanker : null,
    blankerImpulses: Number.isSafeInteger(m.blanker_impulses) && m.blanker_impulses >= 0 ? m.blanker_impulses : null,
    drm: decodeDrm(m.drm),
    acknowledged: m.acknowledged,
  };
}

/**
 * A SoapySDR device's gain stages, antenna sockets and settings from a
 * source state: what is malformed, or missing in an older engine's state,
 * reads as nothing, the rest of the state unaffected.
 * @param {any} m  a parsed JSON message of type "source"
 */
export function decodeDeviceParts(m) {
  /** @param {unknown} value */
  const finite = (value) => typeof value === 'number' && Number.isFinite(value);
  /** @param {unknown} value @returns {value is string} */
  const text = (value) => typeof value === 'string';
  /** @param {unknown} value */
  const object = (value) => typeof value === 'object' && value !== null && !Array.isArray(value);
  /** @type {GainStage[]} */
  const gainStages = Array.isArray(m.gain_stages) ? m.gain_stages
    .filter((/** @type {any} */ s) => object(s) && text(s.name) && Array.isArray(s.gains_db) && s.gains_db.length > 0
      && s.gains_db.every(finite))
    .map((/** @type {any} */ s) => ({ name: s.name, gainsDb: s.gains_db.slice() })) : [];
  /** @type {Record<string, number>} */
  const stageGainsDb = {};
  if (object(m.stage_gains_db)) {
    for (const [name, gain] of Object.entries(m.stage_gains_db)) if (finite(gain)) stageGainsDb[name] = /** @type {number} */ (gain);
  }
  const antennas = Array.isArray(m.antennas) && m.antennas.every(text) ? m.antennas.slice() : [];
  /** @type {DeviceSetting[]} */
  const deviceSettingInfo = Array.isArray(m.device_setting_info) ? m.device_setting_info
    .filter((/** @type {any} */ s) => object(s) && text(s.key) && text(s.name) && text(s.description)
      && SETTING_TYPES.includes(s.type) && Array.isArray(s.options)
      && s.options.every((/** @type {any} */ o) => object(o) && text(o.value) && text(o.name))
      && (s.range === null || (Array.isArray(s.range) && s.range.length === 3 && s.range.every(finite)))
      && (s.type !== 'choice' || s.options.length > 0) && (s.type !== 'number' || s.range !== null))
    .map((/** @type {any} */ s) => ({
      key: s.key, name: s.name, description: s.description, type: s.type,
      options: s.options.map((/** @type {any} */ o) => ({ value: o.value, name: o.name })),
      range: s.range === null ? null : [s.range[0], s.range[1], s.range[2]], integer: s.integer === true,
    })) : [];
  /** @type {Record<string, DeviceValue>} */
  const deviceSettings = {};
  if (object(m.device_settings)) {
    for (const [key, value] of Object.entries(m.device_settings)) {
      if (typeof value === 'boolean' || finite(value) || text(value)) deviceSettings[key] = /** @type {DeviceValue} */ (value);
    }
  }
  return {
    gainStages,
    stageGainsDb,
    antenna: text(m.antenna) ? m.antenna : null,
    antennas,
    deviceSettings,
    deviceSettingInfo,
    deviceRefusal: text(m.device_refusal) && m.device_refusal ? m.device_refusal : null,
  };
}

/**
 * Decode a source state message. Returns null when a field is missing or
 * malformed; settings this interface does not know are left out. The
 * shortwave, antenna power, converter, driver and sample rates fields,
 * which an engine older than them does not send, read as a source without
 * them; so does a converter that this interface does not know. Automatic
 * gain, unknown (null) or not sent, reads as offered. A SoapySDR
 * device's stages, sockets and settings read as `decodeDeviceParts` reads
 * them.
 * @param {any} message  a parsed JSON message of type "source"
 * @returns {SourceState | null}
 */
export function decodeSource(message) {
  /** @param {unknown} value */
  const finite = (value) => typeof value === 'number' && Number.isFinite(value);
  /** @param {unknown} value */
  const textOrNull = (value) => value === null || typeof value === 'string';
  const m = message;
  const valid = typeof m.kind === 'string' && SOURCE_STATUSES.includes(m.status) && typeof m.detail === 'string'
    && textOrNull(m.address) && textOrNull(m.tuner)
    && finite(m.centre_hz) && finite(m.sample_rate_hz) && m.sample_rate_hz > 0
    && (m.gain_db === null || finite(m.gain_db))
    && (m.automatic_gain === undefined || m.automatic_gain === null || typeof m.automatic_gain === 'boolean')
    && (m.ppm === null || finite(m.ppm)) && typeof m.dc_removal === 'boolean'
    && Array.isArray(m.gains_db) && m.gains_db.every(finite)
    && Array.isArray(m.range_hz) && m.range_hz.length === 2 && m.range_hz.every(finite)
    && m.range_hz[0] <= m.range_hz[1]
    && Array.isArray(m.settable) && m.settable.every((/** @type {unknown} */ name) => typeof name === 'string')
    && (m.hf_input === undefined || m.hf_input === null || HF_INPUTS.includes(m.hf_input))
    && (m.hf_inputs === undefined || (Array.isArray(m.hf_inputs)
      && m.hf_inputs.every((/** @type {unknown} */ input) => typeof input === 'string')))
    && (m.direct === undefined || typeof m.direct === 'boolean')
    && (m.rtl_agc === undefined || m.rtl_agc === null || typeof m.rtl_agc === 'boolean')
    && (m.bias_tee === undefined || m.bias_tee === null || typeof m.bias_tee === 'boolean')
    && (m.converter === undefined || m.converter === null || typeof m.converter === 'string')
    && (m.converter_lo_hz === undefined || m.converter_lo_hz === null || (finite(m.converter_lo_hz) && m.converter_lo_hz > 0))
    && (m.centre_in_use_hz === undefined || finite(m.centre_in_use_hz))
    && (m.driver_pll === undefined || m.driver_pll === null || typeof m.driver_pll === 'string')
    && (m.driver === undefined || textOrNull(m.driver))
    && (m.sample_rates_hz === undefined || (Array.isArray(m.sample_rates_hz)
      && m.sample_rates_hz.every((/** @type {unknown} */ rate) => finite(rate) && /** @type {number} */ (rate) > 0)));
  if (!valid) return null;
  return {
    kind: m.kind,
    status: m.status,
    detail: m.detail,
    address: m.address,
    tuner: m.tuner,
    driver: m.driver ?? null,
    centreHz: m.centre_hz,
    centreInUseHz: m.centre_in_use_hz ?? m.centre_hz,
    rateHz: m.sample_rate_hz,
    sampleRatesHz: Array.isArray(m.sample_rates_hz) ? m.sample_rates_hz.slice() : [],
    gainDb: m.gain_db,
    automaticGain: m.automatic_gain !== false,
    ppm: m.ppm,
    dcRemoval: m.dc_removal,
    gainsDb: m.gains_db.slice(),
    ...decodeDeviceParts(m),
    rangeHz: [m.range_hz[0], m.range_hz[1]],
    hfInput: m.hf_input ?? null,
    hfInputs: Array.isArray(m.hf_inputs) ? m.hf_inputs.filter((/** @type {string} */ input) => HF_INPUTS.includes(input)) : [],
    direct: m.direct === true,
    rtlAgc: m.rtl_agc ?? null,
    biasTee: m.bias_tee ?? null,
    converter: CONVERTERS.includes(m.converter) ? m.converter : null,
    converterLoHz: m.converter_lo_hz ?? null,
    driverPll: DRIVER_PLLS.includes(m.driver_pll) ? m.driver_pll : null,
    settable: m.settable.filter((/** @type {string} */ name) => SETTINGS.includes(name)),
    kinds: Array.isArray(m.kinds) ? m.kinds.filter((/** @type {unknown} */ kind) => typeof kind === 'string') : [],
  };
}

/**
 * Decode a bookmarks message: the bookmarks, and their categories, or null
 * for an engine without categories, whose bookmarks are uncategorized.
 * Returns null when an entry is missing a field or holds a malformed one.
 * @param {any} message  a parsed JSON message of type "bookmarks"
 * @returns {{ bookmarks: Bookmark[], categories: BookmarkCategory[] | null } | null}
 */
export function decodeBookmarks(message) {
  if (!Array.isArray(message.bookmarks)) return null;
  /** @type {BookmarkCategory[] | null} */
  let categories = null;
  if (message.categories !== undefined) {
    if (!Array.isArray(message.categories)) return null;
    categories = [];
    for (const c of message.categories) {
      if (c === null || typeof c !== 'object' || !Number.isSafeInteger(c.id) || c.id <= 0 || typeof c.name !== 'string') return null;
      categories.push({ id: c.id, name: c.name });
    }
  }
  /** @param {unknown} value */
  const category = (value) => value === null || (Number.isSafeInteger(value) && /** @type {number} */ (value) > 0);
  /** @type {Bookmark[]} */
  const bookmarks = [];
  for (const b of message.bookmarks) {
    const valid = b !== null && typeof b === 'object' && Number.isSafeInteger(b.id) && b.id > 0
      && typeof b.frequency_hz === 'number' && Number.isFinite(b.frequency_hz)
      && typeof b.name === 'string' && typeof b.mode === 'string' && typeof b.scan === 'boolean'
      && (categories === null ? b.category === undefined || category(b.category) : category(b.category));
    if (!valid) return null;
    bookmarks.push({ id: b.id, frequencyHz: b.frequency_hz, name: b.name, mode: b.mode, scan: b.scan,
      category: categories === null ? null : b.category });
  }
  return { bookmarks, categories };
}

/**
 * Where the antenna stands, in degrees.
 * @typedef {object} AntennaPosition
 * @property {number} latitude   -90 to 90
 * @property {number} longitude  -180 to 180
 */

/**
 * Decode an antenna position message: the position, null when none is
 * set, or undefined for a malformed message.
 * @param {any} message  a parsed JSON message of type "antenna_position"
 * @returns {AntennaPosition | null | undefined}
 */
export function decodeAntennaPosition(message) {
  const { latitude, longitude } = message;
  if (latitude === null && longitude === null) return null;
  if (typeof latitude !== 'number' || !Number.isFinite(latitude) || Math.abs(latitude) > 90) return undefined;
  if (typeof longitude !== 'number' || !Number.isFinite(longitude) || Math.abs(longitude) > 180) return undefined;
  return { latitude, longitude };
}

/**
 * Decode an entity names message: the names by their plugin's id and key,
 * those that are not texts left out, or undefined for a malformed message.
 * @param {any} message  a parsed JSON message of type "entity_names"
 * @returns {Record<string, string> | undefined}
 */
export function decodeEntityNames(message) {
  const { names } = message;
  if (!names || typeof names !== 'object' || Array.isArray(names)) return undefined;
  /** @type {Record<string, string>} */
  const decoded = {};
  for (const [key, name] of Object.entries(names)) if (typeof name === 'string' && name) decoded[key] = name;
  return decoded;
}

/**
 * A key typed for LoRa, as the engine lists it: never the key itself.
 * @typedef {object} LoraKey
 * @property {number} id
 * @property {string} name
 * @property {string} kind  "meshtastic", or a kind that a later engine adds
 */

/**
 * @typedef {object} LoraKeys
 * @property {LoraKey[]} keys
 * @property {number} limit  how many the engine keeps at most
 */

/**
 * Decode a LoRa keys message, or null for a malformed one.
 * @param {any} message  a parsed JSON message of type "lora_keys"
 * @returns {LoraKeys | null}
 */
export function decodeLoraKeys(message) {
  if (!Array.isArray(message.keys) || !Number.isInteger(message.limit)) return null;
  const keys = message.keys.filter((/** @type {any} */ key) => key && Number.isInteger(key.id)
    && typeof key.name === 'string' && key.name && typeof key.kind === 'string');
  return { keys: keys.map((/** @type {any} */ key) => ({ id: key.id, name: key.name, kind: key.kind })),
    limit: message.limit };
}

/**
 * The satellite that the radio shown follows (docs/design/protocol.md, the
 * follow state), or none, with why the latest Follow ended.
 * @typedef {object} FollowState
 * @property {number | null} number    the satellite's catalogue number; null: none followed
 * @property {string} name
 * @property {number} frequencyHz      the downlink followed: the VFO stands on it plus the Doppler and the offset
 * @property {string} mode
 * @property {number} dopplerHz
 * @property {number} offsetHz         the user's, within ±50 kHz
 * @property {number | null} setS      when the pass sets, in seconds since 1970
 * @property {'stopped' | 'set' | 'plugin' | 'satellite' | 'receiver' | 'tuned' | 'scan' | 'pass' | null} ended
 *   why the latest Follow ended, while none runs; null otherwise
 */

const FOLLOW_ENDINGS = ['stopped', 'set', 'plugin', 'satellite', 'receiver', 'tuned', 'scan', 'pass'];

/** No Follow: what an engine without it, or a radio that follows nothing, gives. */
export const NO_FOLLOW = Object.freeze({ number: null, name: '', frequencyHz: 0, mode: '', dopplerHz: 0, offsetHz: 0,
  setS: null, ended: null });

/**
 * Decode a follow state message, or null when malformed.
 * @param {any} message  a parsed JSON message of type "follow"
 * @returns {FollowState | null}
 */
export function decodeFollow(message) {
  const ended = FOLLOW_ENDINGS.includes(message.ended) ? message.ended : null;
  if (message.number === null) return { ...NO_FOLLOW, ended };
  const { number, name, frequency_hz: frequencyHz, mode, doppler_hz: dopplerHz, offset_hz: offsetHz } = message;
  if (!Number.isInteger(number) || number < 1 || typeof name !== 'string' || typeof mode !== 'string'
    || !isFiniteNumber(frequencyHz) || frequencyHz <= 0 || !isFiniteNumber(dopplerHz) || !isFiniteNumber(offsetHz)) {
    return null;
  }
  const setS = isFiniteNumber(message.set_s) ? message.set_s : null;
  return { number, name, frequencyHz, mode, dopplerHz, offsetHz, setS, ended: null };
}

/**
 * One of a satellite's frequencies (docs/design/protocol.md, the satellites message).
 * @typedef {object} SatelliteFrequency
 * @property {number} frequencyHz
 * @property {'downlink' | 'uplink'} direction
 * @property {string} mode     NFM, USB, LSB or CW
 * @property {string} use      voice, aprs, repeater, beacon, telemetry or sstv
 * @property {number | null} toneHz   an uplink's CTCSS tone
 * @property {string | null} path     APRS's uplink's path, such as ARISS
 */

/**
 * A satellite listed: the shipped file's or the user's.
 * @typedef {object} Satellite
 * @property {number} number      its NORAD catalogue number
 * @property {string} name
 * @property {boolean} own        one of the user's, which the satellite message changes and removes
 * @property {boolean} shipped    the shipped file lists its number
 * @property {SatelliteFrequency[]} frequencies
 * @property {{epochS: number, source: 'file' | 'celestrak'} | null} elements  its latest orbital elements' epoch
 */

/**
 * The satellites listed and where their orbital elements come from.
 * @typedef {object} SatellitesState
 * @property {boolean} celestrak               the elements come from CelesTrak, this computer's option
 * @property {number | null} celestrakS        when the latest fetch began, in seconds since 1970
 * @property {string | null} celestrakProblem  why the latest fetch stopped short
 * @property {Satellite[]} satellites
 */

/**
 * The outcome of an import of orbital elements: how many satellites got
 * newer elements, how many sets named none listed, were no newer, were
 * dated more than 30 days after this computer's clock (none from an
 * older engine), or were not valid.
 * @typedef {object} ElementsImport
 * @property {number} imported
 * @property {number} unlisted
 * @property {number} older
 * @property {number} ahead
 * @property {number} invalid
 */

/**
 * @param {any} entry
 * @returns {SatelliteFrequency | null}
 */
function decodeSatelliteFrequency(entry) {
  if (!entry || typeof entry !== 'object') return null;
  const { frequency_hz: frequencyHz, direction, mode, use } = entry;
  if (!Number.isInteger(frequencyHz) || frequencyHz <= 0 || (direction !== 'downlink' && direction !== 'uplink')
    || typeof mode !== 'string' || typeof use !== 'string') return null;
  return { frequencyHz, direction, mode, use, toneHz: isFiniteNumber(entry.tone_hz) ? entry.tone_hz : null,
    path: typeof entry.path === 'string' ? entry.path : null };
}

/**
 * Decode the satellites message, or null when malformed; a malformed
 * satellite or frequency is left out.
 * @param {any} message  a parsed JSON message of type "satellites"
 * @returns {SatellitesState | null}
 */
export function decodeSatellites(message) {
  if (!Array.isArray(message.satellites) || typeof message.celestrak !== 'boolean') return null;
  /** @type {Satellite[]} */
  const satellites = [];
  for (const entry of message.satellites) {
    if (!entry || typeof entry !== 'object' || !Number.isInteger(entry.number) || entry.number < 1
      || typeof entry.name !== 'string' || !entry.name || !Array.isArray(entry.frequencies)) continue;
    const frequencies = entry.frequencies.map(decodeSatelliteFrequency)
      .filter((/** @type {SatelliteFrequency | null} */ one) => one !== null);
    const given = entry.elements, epochS = given && typeof given.epoch === 'string' ? Date.parse(given.epoch) / 1000 : NaN;
    satellites.push({ number: entry.number, name: entry.name, own: entry.own === true, shipped: entry.shipped === true,
      frequencies, elements: Number.isFinite(epochS) ? { epochS, source: given.source === 'celestrak' ? 'celestrak' : 'file' }
        : null });
  }
  return { celestrak: message.celestrak, celestrakS: isFiniteNumber(message.celestrak_s) ? message.celestrak_s : null,
    celestrakProblem: typeof message.celestrak_problem === 'string' && message.celestrak_problem
      ? message.celestrak_problem : null, satellites };
}

/**
 * A satellite received automatically (docs/design/protocol.md, the schedule).
 * @typedef {object} ScheduleAuto
 * @property {number} number
 * @property {string | null} name          null once it is no longer listed
 * @property {number | null} radio         the radio that reads its receiver; null while none does
 * @property {number} minElevationDeg
 * @property {number | null} frequencyHz   the downlink that Follow takes; null: its default
 * @property {boolean} recordAudio
 * @property {boolean} imaging             it sends images: its passes are Meteor-M's
 * @property {string | null} problem       why it has no passes
 */

/**
 * One of their passes over the next 24 hours.
 * @typedef {object} SchedulePass
 * @property {number} number
 * @property {string} name
 * @property {number | null} radio
 * @property {number} riseS
 * @property {number} setS
 * @property {number} takesS               when it takes its receiver: its rise, or the set of the pass that holds it
 * @property {number} highestS
 * @property {number} highestDeg
 * @property {number} riseAzimuthDeg
 * @property {number} setAzimuthDeg
 * @property {boolean} imaging
 * @property {number | null} frequencyHz
 * @property {boolean} recordAudio
 * @property {'scheduled' | 'skipped' | 'unscheduled'} state
 * @property {'skipped' | 'overlap' | 'receiver' | 'refused' | 'below' | null} why
 * @property {string | null} refused       the radio's refusal, with `why` "refused"
 * @property {boolean} added               by hand alone: below the minimum, or once the pass that overlaps it has set
 * @property {boolean} noticed             within its minute's notice, by the engine's clock
 */

/**
 * The schedule: the satellites received automatically and their passes.
 * @typedef {object} ScheduleState
 * @property {ScheduleAuto[]} auto
 * @property {SchedulePass[]} passes
 */

/** No schedule: what an engine without the scheduler gives. */
export const NO_SCHEDULE = Object.freeze({ auto: [], passes: [] });

const PASS_STATES = ['scheduled', 'skipped', 'unscheduled'];
const PASS_WHYS = ['skipped', 'overlap', 'receiver', 'refused', 'below'];

/**
 * Decode the schedule message, or null when malformed; a malformed
 * satellite or pass is left out.
 * @param {any} message  a parsed JSON message of type "schedule"
 * @returns {ScheduleState | null}
 */
export function decodeSchedule(message) {
  if (!Array.isArray(message.auto) || !Array.isArray(message.passes)) return null;
  /** @param {unknown} value */
  const radioOf = (value) => (Number.isInteger(value) && /** @type {number} */ (value) > 0
    ? /** @type {number} */ (value) : null);
  /** @param {unknown} value */
  const hzOf = (value) => (Number.isInteger(value) && /** @type {number} */ (value) > 0
    ? /** @type {number} */ (value) : null);
  /** @type {ScheduleAuto[]} */
  const auto = [];
  for (const entry of message.auto) {
    if (!entry || typeof entry !== 'object' || !Number.isInteger(entry.number) || entry.number < 1
      || !isFiniteNumber(entry.min_elevation_deg)) continue;
    auto.push({ number: entry.number, name: typeof entry.name === 'string' && entry.name ? entry.name : null,
      radio: radioOf(entry.radio), minElevationDeg: entry.min_elevation_deg, frequencyHz: hzOf(entry.frequency_hz),
      recordAudio: entry.record_audio === true, imaging: entry.imaging === true,
      problem: typeof entry.problem === 'string' && entry.problem ? entry.problem : null });
  }
  /** @type {SchedulePass[]} */
  const passes = [];
  for (const entry of message.passes) {
    if (!entry || typeof entry !== 'object' || !Number.isInteger(entry.number) || typeof entry.name !== 'string'
      || !PASS_STATES.includes(entry.state)) continue;
    const times = [entry.rise_s, entry.set_s, entry.takes_s, entry.highest_s, entry.highest_deg,
      entry.rise_azimuth_deg, entry.set_azimuth_deg];
    if (!times.every(isFiniteNumber) || entry.set_s <= entry.rise_s) continue;
    passes.push({ number: entry.number, name: entry.name, radio: radioOf(entry.radio), riseS: entry.rise_s,
      setS: entry.set_s, takesS: entry.takes_s, highestS: entry.highest_s, highestDeg: entry.highest_deg,
      riseAzimuthDeg: entry.rise_azimuth_deg, setAzimuthDeg: entry.set_azimuth_deg, imaging: entry.imaging === true,
      frequencyHz: hzOf(entry.frequency_hz), recordAudio: entry.record_audio === true, state: entry.state,
      why: PASS_WHYS.includes(entry.why) ? entry.why : null,
      refused: typeof entry.refused === 'string' && entry.refused ? entry.refused : null,
      added: entry.added === true, noticed: entry.noticed === true });
  }
  return { auto, passes };
}

/**
 * Decode the outcome of an import of orbital elements, or null when malformed.
 * @param {any} message  a parsed JSON message of type "satellite_elements"
 * @returns {ElementsImport | null}
 */
export function decodeElementsImport(message) {
  const counts = [message.imported, message.unlisted, message.older, message.ahead ?? 0, message.invalid];
  if (!counts.every((count) => Number.isInteger(count) && count >= 0)) return null;
  const [imported, unlisted, older, ahead, invalid] = counts;
  return { imported, unlisted, older, ahead, invalid };
}

/**
 * A map's background: Natural Earth offline (`none`), OpenStreetMap
 * (`osm`), EOX's Sentinel-2 imagery (`satellite`), a custom tile server
 * (`custom`) or a tile file (`file`); the key
 * of the tiles that the server serves under `tiles/KEY/Z/X/Y`, and what the
 * map credits, both null offline.
 * @typedef {object} MapBackgroundState
 * @property {'none' | 'osm' | 'satellite' | 'custom' | 'file'} source
 * @property {string | null} key  null without tiles: offline, or a tile file that cannot be read
 * @property {string | null} attribution
 * @property {number | null} minZoom  a tile file's or the satellite's zooms, null for a tile server's
 * @property {number | null} maxZoom
 */

/**
 * The maps' backgrounds: the first map's, for an older engine's every map,
 * and each plugin's map's by its id, none from an older engine; and, on
 * this computer's interfaces alone, the custom server's address and
 * attribution and the tile file's path, kept for every map while none
 * shows them, null without one, undefined on a remote device.
 * @typedef {MapBackgroundState & {
 *   maps: Record<string, MapBackgroundState>,
 *   customUrl: string | null | undefined,
 *   customAttribution: string | null | undefined,
 *   file: string | null | undefined,
 *   fileProblem: string | null | undefined}} MapTiles  fileProblem: why the tile file that a map shows cannot be read
 */

/**
 * The background that ``plugin``'s map shows: its own, or, from an older engine, every map's.
 * @param {MapTiles} tiles
 * @param {string} plugin
 * @returns {MapBackgroundState}
 */
export function mapBackgroundOf(tiles, plugin) {
  return Object.hasOwn(tiles.maps, plugin) ? tiles.maps[plugin] : tiles;
}

const MAP_SOURCES = ['none', 'osm', 'satellite', 'custom', 'file'];
const MAP_MAX_ZOOM = 19;

/**
 * Decode one map's background, or null for a malformed one.
 * @param {any} message  the map tiles message, or one of its `maps`
 * @returns {MapBackgroundState | null}
 */
function decodeBackground(message) {
  if (typeof message !== 'object' || message === null) return null;
  const { source, key, attribution } = message;
  if (!MAP_SOURCES.includes(source)) return null;
  // A tile file that cannot be read shows no tiles, as offline.
  const tiles = source === 'none' || (source === 'file' && key === null) ? false
    : typeof key === 'string' && /^[0-9a-f]{16}$/.test(key) && typeof attribution === 'string' && attribution !== ''
      ? true : null;
  if (tiles === null || (!tiles && (key !== null || attribution !== null))) return null;
  const minZoom = message.min_zoom ?? null;
  const maxZoom = message.max_zoom ?? null;
  if ((source === 'file' || source === 'satellite') && tiles) {
    if (![minZoom, maxZoom].every((zoom) => Number.isInteger(zoom) && zoom >= 0 && zoom <= MAP_MAX_ZOOM)
      || minZoom > maxZoom) return null;
  } else if (minZoom !== null || maxZoom !== null) {
    return null;
  }
  return { source, key, attribution, minZoom, maxZoom };
}

/**
 * Decode a map tiles message, or null for a malformed one.
 * @param {any} message  a parsed JSON message of type "map_tiles"
 * @returns {MapTiles | null}
 */
export function decodeMapTiles(message) {
  const first = decodeBackground(message);
  if (!first) return null;
  /** @type {Record<string, MapBackgroundState>} */
  const maps = {};
  if (message.maps !== undefined) {
    if (typeof message.maps !== 'object' || message.maps === null || Array.isArray(message.maps)) return null;
    for (const [plugin, shown] of Object.entries(message.maps)) {
      const background = decodeBackground(shown);
      if (!background) return null;
      maps[plugin] = background;
    }
  }
  /** @param {unknown} value */
  const optional = (value) => (value === undefined || value === null || typeof value === 'string' ? value : false);
  const customUrl = optional(message.custom_url);
  const customAttribution = optional(message.custom_attribution);
  const file = optional(message.file);
  const fileProblem = optional(message.file_problem);
  if (customUrl === false || customAttribution === false || file === false || fileProblem === false) return null;
  return { ...first, maps, customUrl, customAttribution, file, fileProblem };
}

/**
 * Decode a band plan message: the plan in use, or null for a malformed one.
 * @param {any} message  a parsed JSON message of type "band_plan"
 * @returns {string | null}
 */
export function decodeBandPlan(message) {
  return typeof message.plan === 'string' && message.plan ? message.plan : null;
}

/**
 * The band plans that a hello lists, leaving out malformed entries: none
 * from an engine older than the choice of plan.
 * @param {unknown} list  the hello's `band_plans`
 * @returns {BandPlanChoice[]}
 */
export function decodeBandPlans(list) {
  if (!Array.isArray(list)) return [];
  return list.filter((entry) => entry && typeof entry === 'object' && typeof entry.id === 'string' && entry.id
    && typeof entry.name === 'string' && entry.name).map((entry) => ({ id: entry.id, name: entry.name }));
}

/**
 * A value of the voice's settings as the hello gives it: a text, a number,
 * true or false, or null.
 * @typedef {string | number | boolean | null} VoiceValue
 */

/**
 * The VFO's voice's settings at their defaults, as the hello gives them
 * (docs/design/protocol.md, the hello's `voice`), which the interface
 * shows greyed: the Voice card's `settings`, Settings' Transmit part's
 * `identification`, and what each may be, `choices`, each a list of texts
 * or numbers, or a number.
 * @typedef {object} VoiceDefaults
 * @property {Record<string, VoiceValue>} settings
 * @property {Record<string, VoiceValue>} identification
 * @property {Record<string, (string | number)[] | number>} choices
 */

/**
 * The hello's `voice`, or null from an engine older than the voice or a
 * malformed one; values of another kind left out.
 * @param {unknown} value
 * @returns {VoiceDefaults | null}
 */
export function decodeVoice(value) {
  if (!value || typeof value !== 'object') return null;
  const { settings, identification, choices } = /** @type {Record<string, unknown>} */ (value);
  /** @param {unknown} one */
  const isObject = (one) => !!one && typeof one === 'object' && !Array.isArray(one);
  if (!isObject(settings) || !isObject(identification) || !isObject(choices)) return null;
  /** @param {unknown} one @returns {one is VoiceValue} */
  const isValue = (one) => one === null || typeof one === 'string' || typeof one === 'boolean'
    || (typeof one === 'number' && Number.isFinite(one));
  /** @param {object} record */
  const values = (record) => Object.fromEntries(Object.entries(record).filter(([, one]) => isValue(one)));
  /** @type {Record<string, (string | number)[] | number>} */
  const lists = {};
  for (const [key, one] of Object.entries(/** @type {object} */ (choices))) {
    if (typeof one === 'number' && Number.isFinite(one)) lists[key] = one;
    else if (Array.isArray(one)) {
      lists[key] = one.filter((item) => typeof item === 'string' || (typeof item === 'number' && Number.isFinite(item)));
    }
  }
  return { settings: values(/** @type {object} */ (settings)), identification: values(/** @type {object} */ (identification)),
    choices: lists };
}

/**
 * The plugins that a hello lists, leaving out malformed entries: none from
 * an engine older than the plugins.
 * @param {unknown} list  the hello's `plugins`
 * @returns {PluginEntry[]}
 */
export function decodePlugins(list) {
  if (!Array.isArray(list)) return [];
  return list.filter((entry) => entry && typeof entry === 'object' && typeof entry.id === 'string' && entry.id
    && typeof entry.name === 'string' && entry.name)
    .map((entry) => {
      const input = typeof entry.input === 'string' ? entry.input : '';
      /** @param {unknown} list */
      const strings = (list) => (Array.isArray(list)
        ? list.filter((/** @type {unknown} */ one) => typeof one === 'string' && one) : []);
      const inputs = strings(entry.inputs);
      const names = strings(entry.entity_names);
      return {
        id: entry.id, name: entry.name, family: entry.family === 'private' ? 'private' : 'open',
        input, inputs: inputs.length ? inputs : [input], modes: strings(entry.modes), reserves: entry.reserves === true,
        views: Array.isArray(entry.views)
          ? entry.views.filter((/** @type {unknown} */ view) => typeof view === 'string') : [],
        // An engine older than the names and the tracks' length: the core's own.
        entityNames: names.length === 2 ? { one: names[0], several: names[1] }
          : { one: 'entity', several: 'entities' },
        trackS: isFiniteNumber(entry.track_s) && entry.track_s > 0 ? entry.track_s : 120,
        // An engine older than the saved journals: none.
        journal: typeof entry.journal === 'string' && entry.journal ? entry.journal : null,
        settings: Array.isArray(entry.settings) ? entry.settings.map(decodePluginSetting)
          .filter((/** @type {PluginSetting | null} */ setting) => setting !== null) : [],
        // An engine older than the suggestion: none.
        suggested: decodeSuggested(entry.suggested),
        // An engine older than the local outputs: none.
        outputs: Array.isArray(entry.outputs) ? entry.outputs.filter((/** @type {any} */ o) => o
          && typeof o.name === 'string' && o.name && typeof o.label === 'string' && o.label && isPort(o.port))
          // An engine older than the UDP outputs: every output listens on TCP.
          .map((/** @type {any} */ o) => ({ name: o.name, label: o.label, port: o.port,
            kind: o.kind === 'udp' ? 'udp' : 'tcp' })) : [],
        // An engine older than the transmit functions: none.
        transmit: Array.isArray(entry.transmit) ? entry.transmit.filter((/** @type {any} */ f) => f
          && typeof f.id === 'string' && f.id && typeof f.name === 'string' && f.name
          && typeof f.line === 'string' && f.line)
          .map((/** @type {any} */ f) => ({
            id: f.id, name: f.name, line: f.line,
            // An engine older than the functions' settings: none.
            settings: transmitSettings(f.settings),
          })) : [],
        // An engine older than what they share: nothing.
        transmitPart: entry.transmit_part && typeof entry.transmit_part.note === 'string'
          && typeof entry.transmit_part.why === 'string'
          ? { note: entry.transmit_part.note, why: entry.transmit_part.why,
            settings: transmitSettings(entry.transmit_part.settings) } : null,
        // An engine older than the groups: a table in one piece.
        groups: Array.isArray(entry.groups) ? entry.groups.filter((/** @type {any} */ g) => g
          && typeof g.value === 'string' && g.value && typeof g.name === 'string' && g.name)
          .map((/** @type {any} */ g) => ({ value: g.value, name: g.name })) : [],
        // An engine older than the names: none.
        names: entry.names === true,
        // An engine older than the notes: none.
        notes: Array.isArray(entry.notes) ? entry.notes.filter((/** @type {any} */ n) => n
          && typeof n.group === 'string' && n.group && typeof n.text === 'string' && n.text)
          .map((/** @type {any} */ n) => ({ group: n.group, text: n.text })) : [],
        // An engine older than the map once placed: its map from the start.
        mapOncePlaced: entry.map_once_placed === true,
        // An engine older than the journal's name: Journal.
        journalName: typeof entry.journal_name === 'string' && entry.journal_name ? entry.journal_name : 'Journal',
        keys: entry.keys === true,
      };
    });
}

/**
 * The settings of a plugin's suggestion by the band plan's types, each a
 * setting's value by its key; what is not one left out.
 * @param {unknown} value
 * @returns {Record<string, Record<string, boolean | string | number>>}
 */
function decodeSuggested(value) {
  /** @type {Record<string, Record<string, boolean | string | number>>} */
  const out = {};
  if (!value || typeof value !== 'object' || Array.isArray(value)) return out;
  for (const [kind, settings] of Object.entries(value)) {
    if (!settings || typeof settings !== 'object' || Array.isArray(settings)) continue;
    /** @type {Record<string, boolean | string | number>} */
    const kept = {};
    for (const [key, one] of Object.entries(settings)) {
      if (typeof one === 'boolean' || typeof one === 'string' || isFiniteNumber(one)) kept[key] = one;
    }
    out[kind] = kept;
  }
  return out;
}

/**
 * @param {unknown} value
 * @returns {value is number}
 */
const isFiniteNumber = (value) => typeof value === 'number' && Number.isFinite(value);

/**
 * @param {unknown} value
 * @returns {value is number}
 */
const isPort = (value) => Number.isInteger(value) && /** @type {number} */ (value) >= 0
  && /** @type {number} */ (value) <= 65535;

/**
 * The settings of a plugin's transmit functions, each a label and its text;
 * those malformed left out.
 * @param {any} settings
 * @returns {{label: string, value: string}[]}
 */
function transmitSettings(settings) {
  return Array.isArray(settings) ? settings.filter((one) => one
    && typeof one.label === 'string' && one.label && typeof one.value === 'string')
    .map((one) => ({ label: one.label, value: one.value })) : [];
}

/**
 * One of the hello's settings of a plugin, or null when malformed: an
 * interface cannot offer it.
 * @param {any} s
 * @returns {PluginSetting | null}
 */
function decodePluginSetting(s) {
  if (!s || typeof s !== 'object' || typeof s.key !== 'string' || !s.key || typeof s.name !== 'string') return null;
  // An engine older than the groups, or the hints: none.
  const group = typeof s.group === 'string' ? s.group : '';
  const hint = typeof s.hint === 'string' ? s.hint : '';
  if (s.type === 'bool') {
    if (typeof s.default !== 'boolean') return null;
    return { key: s.key, name: s.name, type: 'bool', default: s.default, options: [], range: null, integer: false,
      planned: false, group, hint: '' };
  }
  if (s.type === 'choice') {
    if (!Array.isArray(s.options)) return null;
    const options = s.options.filter((/** @type {any} */ o) => o && typeof o.value === 'string'
      && typeof o.name === 'string').map((/** @type {any} */ o) => ({ value: o.value, name: o.name }));
    if (!options.length || !options.some((/** @type {{value: string}} */ o) => o.value === s.default)) return null;
    return { key: s.key, name: s.name, type: 'choice', default: s.default, options, range: null, integer: false,
      planned: false, group, hint: '' };
  }
  if (s.type === 'text') {
    // A text that its plugin checks, such as the ISM sensors' described protocols, which a form of its own shows.
    if (typeof s.default !== 'string') return null;
    return { key: s.key, name: s.name, type: 'text', default: s.default, options: [], range: null, integer: false,
      planned: false, group, hint };
  }
  if (s.type === 'number') {
    const range = s.range;
    if (!isFiniteNumber(s.default) || !Array.isArray(range) || range.length !== 3 || !range.every(isFiniteNumber)
      || range[0] > range[1] || range[2] < 0) return null;
    return { key: s.key, name: s.name, type: 'number', default: s.default, options: [],
      range: [range[0], range[1], range[2]], integer: s.integer === true, planned: s.planned === true, group,
      hint: s.planned === true ? '' : hint };
  }
  return null;
}

/** @type {readonly string[]} */
const PLUGIN_STATES = ['off', 'running', 'waiting', 'stopped'];

/**
 * Decode a plugins state message, or null when a field is missing or
 * malformed; an entry's `frequency_hz` and `input`, which an engine older
 * than them does not send, are null missing or malformed.
 * @param {any} message  a parsed JSON message of type "plugins"
 * @returns {PluginsState | null}
 */
export function decodePluginsState(message) {
  const m = message;
  if (!Array.isArray(m.plugins) || !(m.holder === null || typeof m.holder === 'string')) return null;
  /** @type {PluginState[]} */
  const plugins = [];
  for (const p of m.plugins) {
    if (!p || typeof p !== 'object' || typeof p.id !== 'string' || !PLUGIN_STATES.includes(p.state)
      || !(p.why === null || typeof p.why === 'string') || !p.settings || typeof p.settings !== 'object'
      || Array.isArray(p.settings) || !isFiniteNumber(p.lost_s)) return null;
    /** @type {Record<string, boolean | string | number>} */
    const settings = {};
    for (const [key, value] of Object.entries(p.settings)) {
      if (typeof value === 'boolean' || typeof value === 'string' || isFiniteNumber(value)) settings[key] = value;
      else return null;
    }
    plugins.push({ id: p.id, state: p.state, why: p.why, settings, lostS: p.lost_s,
      frequencyHz: isFiniteNumber(p.frequency_hz) ? p.frequency_hz : null,
      input: typeof p.input === 'string' && p.input ? p.input : null,
      channel: p.channel && typeof p.channel === 'object' && isFiniteNumber(p.channel.width_hz)
        && isFiniteNumber(p.channel.rate_hz) && p.channel.width_hz > 0 && p.channel.rate_hz > 0
        ? { widthHz: p.channel.width_hz, rateHz: p.channel.rate_hz } : null,
      channels: decodeChannels(p.channels),
      fromPlan: Array.isArray(p.from_plan) ? p.from_plan.filter((/** @type {unknown} */ key) => typeof key === 'string')
        : [],
      journal: decodeSavedJournal(p.journal), journalStopped: decodeJournalStop(p.journal_stopped),
      outputs: decodeOutputs(p.outputs),
      refused: Number.isInteger(p.refused) && p.refused >= 0 ? p.refused : 0,
      imageProblem: typeof p.image_problem === 'string' && p.image_problem ? p.image_problem : null,
      imageProblemNumber: Number.isSafeInteger(p.image_problem_number)
        ? /** @type {number} */ (p.image_problem_number) : null,
      recording: decodeDecodedRecording(p.recording), channelIq: decodeSavedJournal(p.channel_iq),
      channelIqStopped: decodeJournalStop(p.channel_iq_stopped), hop: decodeHop(p.hop),
      reservation: decodeReservation(p.reservation) });
  }
  return { plugins, holder: m.holder };
}

/**
 * The channels that a plugin takes at once, from the plugins state: null
 * for a plugin that takes no such input, or from an engine older than the
 * field; a malformed one left out.
 * @param {unknown} channels
 * @returns {PluginChannel[] | null}
 */
function decodeChannels(channels) {
  if (!Array.isArray(channels)) return null;
  return channels.filter((c) => c && typeof c === 'object' && isFiniteNumber(c.frequency_hz)
    && isFiniteNumber(c.width_hz) && isFiniteNumber(c.rate_hz) && c.width_hz > 0 && c.rate_hz > 0
    && typeof c.label === 'string')
    .map((c) => ({ frequencyHz: c.frequency_hz, widthHz: c.width_hz, rateHz: c.rate_hz, label: c.label,
      cost: isFiniteNumber(c.cost) && c.cost >= 1 ? c.cost : 1 }));
}

/**
 * A plugin's local outputs' states, from the plugins state: none from an
 * engine older than them, a malformed one left out.
 * @param {unknown} outputs
 * @returns {OutputState[]}
 */
function decodeOutputs(outputs) {
  if (!Array.isArray(outputs)) return [];
  return outputs.filter((o) => o && typeof o === 'object' && typeof o.name === 'string' && o.name
    && typeof o.on === 'boolean' && isPort(o.port) && (o.listening === null || isPort(o.listening))
    && Number.isInteger(o.clients) && o.clients >= 0 && (o.why === null || typeof o.why === 'string'))
    .map((o) => ({ name: o.name, on: o.on, port: o.port, listening: o.listening, clients: o.clients, why: o.why }));
}

/**
 * A plugin's saved journal, from the plugins state; null for none, or a
 * malformed one, and from an engine older than the saved journals.
 * @param {any} j
 * @returns {SavedJournal | null}
 */
function decodeSavedJournal(j) {
  if (!j || typeof j !== 'object' || !(j.file === null || typeof j.file === 'string') || !isFiniteNumber(j.started)
    || !isFiniteNumber(j.bytes) || j.bytes < 0) return null;
  // An engine older than the journals in parts: its one file, if made.
  const named = Array.isArray(j.files)
    && j.files.every((/** @type {unknown} */ file) => typeof file === 'string' && file !== '');
  const files = named ? j.files : (j.file === null ? [] : [j.file]);
  return { file: j.file, startedS: j.started, bytes: j.bytes, files };
}

/**
 * The I/Q recording that a plugin decodes, from the plugins state; null
 * for none, or a malformed one, and from an engine older than the field.
 * @param {any} r
 * @returns {DecodedRecording | null}
 */
function decodeDecodedRecording(r) {
  if (!r || typeof r !== 'object' || typeof r.name !== 'string' || !r.name || !isFiniteNumber(r.seconds)
    || r.seconds < 0 || !isFiniteNumber(r.read) || r.read < 0 || r.read > 1 || typeof r.ended !== 'boolean') {
    return null;
  }
  return { name: r.name, seconds: r.seconds, read: r.read, ended: r.ended };
}

/**
 * A plugins state's `hop`, null where it is none or malformed.
 * @param {unknown} hop
 * @returns {PluginHop | null}
 */
function decodeHop(hop) {
  if (!hop || typeof hop !== 'object') return null;
  const h = /** @type {Record<string, unknown>} */ (hop);
  /** @param {unknown} value */
  const text = (value) => (typeof value === 'string' && value ? value : null);
  const band = text(h.band);
  const next = band === null ? null : text(h.next);
  return { band, next, nextS: next !== null && isFiniteNumber(h.next_s) ? h.next_s : null,
    skipped: band === null ? null : text(h.skipped), why: band === null ? null : text(h.why),
    reserveWhy: band === null ? text(h.reserve_why) : null };
}

/**
 * A plugins state's `reservation`, null where it is none or malformed.
 * @param {unknown} reservation
 * @returns {PluginReservation | null}
 */
function decodeReservation(reservation) {
  if (!reservation || typeof reservation !== 'object') return null;
  const r = /** @type {Record<string, unknown>} */ (reservation);
  /** @param {unknown} value */
  const text = (value) => (typeof value === 'string' && value ? value : null);
  /** @type {Record<string, string[]>} */
  const offered = {};
  if (r.offered && typeof r.offered === 'object') {
    for (const [key, options] of Object.entries(r.offered)) {
      if (Array.isArray(options)) offered[key] = options.filter((option) => typeof option === 'string');
    }
  }
  return { label: text(r.label), why: text(r.why), offered,
    frequenciesHz: Array.isArray(r.frequencies_hz) ? r.frequencies_hz.filter(isFiniteNumber) : [] };
}

/**
 * Why a plugin's journal stopped by itself, from the plugins state; null
 * for none, or a malformed one.
 * @param {any} stop
 * @returns {JournalStop | null}
 */
function decodeJournalStop(stop) {
  if (!stop || typeof stop !== 'object' || typeof stop.reason !== 'string' || typeof stop.detail !== 'string') {
    return null;
  }
  return { reason: stop.reason, detail: stop.detail };
}

/**
 * Decode a plugin's results, or null when a field is missing or malformed.
 * @param {any} message  a parsed JSON message of type "plugin_results"
 * @returns {PluginResults | null}
 */
export function decodePluginResults(message) {
  const m = message;
  /** @param {unknown} fields */
  const isFields = (fields) => !!fields && typeof fields === 'object' && !Array.isArray(fields);
  if (typeof m.id !== 'string' || typeof m.reset !== 'boolean' || !Array.isArray(m.entities)
    || !Array.isArray(m.messages)) return null;
  /** @type {PluginEntity[]} */
  const entities = [];
  for (const e of m.entities) {
    if (!e || typeof e.key !== 'string' || !isFiniteNumber(e.first_s) || !isFiniteNumber(e.last_s)
      || !isFiniteNumber(e.news) || !isFields(e.fields)) return null;
    entities.push({ key: e.key, firstS: e.first_s, lastS: e.last_s, news: e.news, fields: e.fields });
  }
  /** @type {PluginMessage[]} */
  const messages = [];
  for (const g of m.messages) {
    if (!g || !isFiniteNumber(g.sequence) || !isFiniteNumber(g.time_s) || !isFields(g.fields)) return null;
    messages.push({ sequence: g.sequence, timeS: g.time_s, fields: g.fields });
  }
  /** @type {PluginImage[] | null} */
  let images = null;
  if (m.images !== undefined) {
    if (!Array.isArray(m.images)) return null;
    images = [];
    for (const i of m.images) {
      if (!i || !isCount(i.number) || i.number < 1 || !isFiniteNumber(i.started_s) || typeof i.label !== 'string'
        || !isCount(i.width) || i.width < 1 || !isCount(i.height) || i.height < 1 || !isFields(i.fields)
        || !isCount(i.bytes) || typeof i.saved !== 'boolean') return null;
      // Its views, which an engine older than them (2026-12-19) does not send: none.
      const views = i.views ?? [], viewsBytes = i.views_bytes ?? [];
      if (!Array.isArray(views) || !views.every((view) => typeof view === 'string' && VIEW_NAME.test(view))
        || new Set(views).size !== views.length || !Array.isArray(viewsBytes)
        || viewsBytes.length !== views.length || !viewsBytes.every(isCount) || views.includes(OVERLAY_VIEW)) {
        return null;
      }
      // Its overlay, which an engine older than it (2026-12-20) does not send: none.
      const overlayBytes = i.overlay_bytes ?? 0;
      if (!isCount(overlayBytes)) return null;
      // Its thumbnail and whether it has a mesh, which an engine older than them (2026-12-25) does not send: neither.
      const thumbnailBytes = i.thumbnail_bytes ?? 0;
      if (!isCount(thumbnailBytes)) return null;
      images.push({ number: i.number, key: typeof i.key === 'string' ? i.key : '', startedS: i.started_s, label: i.label, width: i.width, height: i.height,
        fields: i.fields, bytes: i.bytes, saved: i.saved, views, viewsBytes, overlayBytes,
        thumbnailBytes, placed: i.mesh === true });
    }
  }
  const d = m.dropped;
  const dropped = d && isCount(d.count) && isCount(d.of) && d.count <= d.of ? { count: d.count, of: d.of } : null;
  return { id: m.id, reset: m.reset, entities, messages, images, dropped };
}

/** @param {unknown} n */
const isCount = (n) => Number.isSafeInteger(n) && /** @type {number} */ (n) >= 0;

/** A view's name, as the engine names them (core.VIEW_NAME_MAX): small letters and digits, 16 at most. */
const VIEW_NAME = /^[a-z][a-z0-9]{0,15}$/;
/** The name under which an image's overlay is asked for, no view's (plugins/core.py's OVERLAY_VIEW). */
export const OVERLAY_VIEW = 'overlay';
/** The name under which an image's mesh is asked for alone (plugins/core.py's MESH_VIEW). */
export const MESH_VIEW = 'mesh';

/**
 * Bytes from base64, or null when it is not base64.
 * @param {string} text
 * @returns {Uint8Array<ArrayBuffer> | null}
 */
function fromBase64(text) {
  let binary;
  try {
    binary = atob(text);
  } catch {
    return null;
  }
  return Uint8Array.from(binary, (c) => c.charCodeAt(0));
}

/** An image's side at most, as the engine's PNG files keep it (pngfile.MAX_SIDE). */
const MAX_SIDE = 8192;

/**
 * Decode what a plugin that gives images shows, or null when a field is
 * missing or malformed: pixels that are not the rows they say.
 * @param {any} message  a parsed JSON message of type "plugin_live"
 * @returns {PluginLive | null}
 */
export function decodePluginLive(message) {
  const m = message;
  /** @param {unknown} fields */
  const isFields = (fields) => !!fields && typeof fields === 'object' && !Array.isArray(fields);
  if (typeof m.id !== 'string' || !isFields(m.fields)) return null;
  const i = m.image;
  if (i === null) return { id: m.id, fields: m.fields, image: null };
  if (!i || typeof i !== 'object' || typeof i.key !== 'string' || !isFiniteNumber(i.started_s)
    || typeof i.label !== 'string' || !isCount(i.width) || i.width < 1 || i.width > MAX_SIDE
    || !isCount(i.height) || i.height < 1 || i.height > MAX_SIDE || !isCount(i.rows) || i.rows > i.height
    || !isCount(i.first_row) || i.first_row > i.rows || !isFields(i.fields) || typeof i.pixels !== 'string') return null;
  const pixels = fromBase64(i.pixels);
  const grey = i.grey === true;
  if (!pixels || pixels.length !== (i.rows - i.first_row) * i.width * (grey ? 1 : 3)) return null;
  return { id: m.id, fields: m.fields, image: { key: i.key, startedS: i.started_s, label: i.label, width: i.width,
    height: i.height, rows: i.rows, firstRow: i.first_row, fields: i.fields, grey, pixels } };
}

/** How a PNG file begins. */
const PNG_SIGNATURE = [0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A];

/**
 * Decode one of a plugin's images, or its mesh alone, or null when a
 * field is missing or malformed, or its bytes are no PNG file.
 * @param {any} message  a parsed JSON message of type "plugin_image"
 * @returns {PluginImageFile | null}
 */
export function decodePluginImage(message) {
  const m = message;
  if (typeof m.id !== 'string' || !isCount(m.number) || m.number < 1) return null;
  const view = m.view ?? null;
  if (view !== null && (typeof view !== 'string' || (view !== '' && !VIEW_NAME.test(view)))) return null;
  const alone = view === MESH_VIEW && m.data === undefined;
  const png = typeof m.data === 'string' ? fromBase64(m.data) : null;
  if (!alone && (!png || !PNG_SIGNATURE.every((byte, n) => png[n] === byte))) return null;
  // Its mesh, which an engine older than it (2026-12-20) does not send: none.
  const mesh = m.mesh === undefined ? null : decodeMesh(m.mesh);
  if (mesh === undefined || (alone && !mesh)) return null;
  return { id: m.id, number: m.number, view, png, mesh };
}

/**
 * An image's mesh, or undefined when malformed.
 * @param {any} m
 * @returns {ImageMesh | undefined}
 */
function decodeMesh(m) {
  if (typeof m !== 'object' || m === null) return undefined;
  const { rows, columns, latitude, longitude } = m;
  /** @param {unknown} axis */
  const growing = (axis) => Array.isArray(axis) && axis.length >= 2
    && axis.every((value, n) => typeof value === 'number' && Number.isFinite(value) && value >= 0
      && (n === 0 || value > axis[n - 1]));
  if (!growing(rows) || !growing(columns)) return undefined;
  const count = rows.length * columns.length;
  if (count > MESH_POINTS_MAX) return undefined;
  /** @param {unknown} values @param {number} limit */
  const degrees = (values, limit) => {
    if (!Array.isArray(values) || values.length !== count) return null;
    const out = new Float64Array(count);
    for (let n = 0; n < count; n++) {
      const value = values[n];
      if (value === null) out[n] = NaN;
      else if (typeof value === 'number' && Math.abs(value) <= limit) out[n] = value;
      else return null;
    }
    return out;
  };
  const lat = degrees(latitude, 90);
  const lon = degrees(longitude, 180);
  if (!lat || !lon || lat.some((value, n) => Number.isNaN(value) !== Number.isNaN(lon[n]))) return undefined;
  return { rows, columns, latitude: lat, longitude: lon };
}

/**
 * Decode a scanner state message. Returns null when a field is missing or
 * malformed, apart from the sweep's, which an engine older than the sweep
 * does not send: without them, or with one malformed, the sweep is null,
 * and its listening and passes, which an older engine does not send:
 * missing or malformed, they are null;
 * the memory scan's windows, which an engine older than them does not
 * send: missing or malformed, they are null; and the signals scan's, which
 * an engine older than it does not send: the longest listening time and
 * the signals scan's progress are null, missing or malformed.
 * @param {any} message  a parsed JSON message of type "scanner"
 * @returns {ScannerState | null}
 */
export function decodeScanner(message) {
  const m = message;
  const memory = m.memory;
  const valid = typeof m.detection === 'boolean' && typeof m.threshold_db === 'number'
    && Number.isFinite(m.threshold_db) && Array.isArray(m.ignored_hz)
    && m.ignored_hz.every((/** @type {unknown} */ f) => typeof f === 'number' && Number.isFinite(f))
    && typeof m.resume_s === 'number' && Number.isFinite(m.resume_s)
    && (m.scan === null || typeof m.scan === 'string') && (m.stopped === null || typeof m.stopped === 'string')
    && memory !== null && typeof memory === 'object' && Array.isArray(memory.watched)
    && memory.watched.every((/** @type {unknown} */ id) => Number.isSafeInteger(id))
    && (memory.state === null || typeof memory.state === 'string')
    && (memory.bookmark_id === null || Number.isSafeInteger(memory.bookmark_id));
  if (!valid) return null;
  return {
    detection: m.detection,
    thresholdDb: m.threshold_db,
    ignoredHz: m.ignored_hz.slice(),
    resumeS: m.resume_s,
    listenS: typeof m.listen_s === 'number' && Number.isFinite(m.listen_s) && m.listen_s > 0 ? m.listen_s : null,
    scan: m.scan,
    stopped: m.stopped,
    stoppedScan: typeof m.stopped_scan === 'string' ? m.stopped_scan : null,
    memory: {
      watched: memory.watched.slice(),
      windows: countOrNull(memory.windows),
      window: countOrNull(memory.window),
      state: memory.state,
      bookmarkId: memory.bookmark_id,
    },
    sweep: decodeSweep(m),
    signals: decodeSignalScan(m.signals),
  };
}

/**
 * The signals scan's progress in a scanner state message, or null when it
 * is missing or malformed.
 * @param {any} progress  the message's `signals`
 * @returns {SignalScanState | null}
 */
function decodeSignalScan(progress) {
  const valid = progress !== null && typeof progress === 'object'
    && (progress.state === null || typeof progress.state === 'string')
    && (progress.frequency_hz === null || (typeof progress.frequency_hz === 'number' && Number.isFinite(progress.frequency_hz)));
  return valid ? { state: progress.state, frequencyHz: progress.frequency_hz } : null;
}

/**
 * A count in a message: a whole number from 0, or null when it is missing or
 * malformed.
 * @param {unknown} n
 * @returns {number | null}
 */
function countOrNull(n) {
  return typeof n === 'number' && Number.isSafeInteger(n) && n >= 0 ? n : null;
}

/**
 * The sweep's settings and progress in a scanner state message, or null when
 * one is missing or malformed.
 * @param {any} m  a parsed JSON message of type "scanner"
 * @returns {SweepState | null}
 */
function decodeSweep(m) {
  const progress = m.sweep;
  if (progress === null || typeof progress !== 'object') return null;
  const counts = [progress.windows, progress.window, progress.passes];
  const valid = [m.sweep_low_hz, m.sweep_high_hz, m.sweep_window_s].every(
    (/** @type {unknown} */ v) => typeof v === 'number' && Number.isFinite(v) && v > 0)
    && (counts.every((n) => n === null) || counts.every((n) => Number.isSafeInteger(n) && n >= 0));
  if (!valid) return null;
  const listen = typeof m.sweep_listen === 'boolean' ? m.sweep_listen : null;
  return {
    lowHz: m.sweep_low_hz,
    highHz: m.sweep_high_hz,
    windowS: m.sweep_window_s,
    listen,
    passes: listen === null ? null : passesOrNull(m.sweep_passes),
    windows: progress.windows,
    window: progress.window,
    passesDone: progress.passes,
    passesSet: passesOrNull(progress.passes_set),
  };
}

/**
 * A number of passes in a message, from 1 to 99, or null when endless,
 * missing or malformed.
 * @param {unknown} n
 * @returns {number | null}
 */
function passesOrNull(n) {
  return typeof n === 'number' && Number.isSafeInteger(n) && n >= 1 && n <= 99 ? n : null;
}

/**
 * Decode a peaks message. Returns null when an entry is missing a field or
 * holds a malformed one.
 * @param {any} message  a parsed JSON message of type "peaks"
 * @returns {Peak[] | null}
 */
export function decodePeaks(message) {
  if (!Array.isArray(message.peaks)) return null;
  /** @param {unknown} value */
  const finite = (value) => typeof value === 'number' && Number.isFinite(value);
  /** @type {Peak[]} */
  const peaks = [];
  for (const p of message.peaks) {
    const valid = p !== null && typeof p === 'object' && finite(p.frequency_hz) && finite(p.width_hz)
      && finite(p.margin_db) && typeof p.active === 'boolean' && finite(p.age_s);
    if (!valid) return null;
    peaks.push({ frequencyHz: p.frequency_hz, channelHz: finite(p.channel_hz) ? p.channel_hz : p.frequency_hz,
      widthHz: p.width_hz, marginDb: p.margin_db, active: p.active, ageS: p.age_s });
  }
  return peaks;
}

/**
 * Decode an observations message. Returns null when it holds no list, or
 * holds a malformed channel.
 * @param {any} message  a parsed JSON message of type "observations"
 * @returns {Observation[] | null}
 */
export function decodeObservations(message) {
  if (!Array.isArray(message.channels)) return null;
  /** @param {unknown} value */
  const finite = (value) => typeof value === 'number' && Number.isFinite(value);
  /** @type {Observation[]} */
  const channels = [];
  for (const c of message.channels) {
    const valid = c !== null && typeof c === 'object' && finite(c.frequency_hz) && finite(c.first_s)
      && finite(c.last_s) && Number.isSafeInteger(c.transmissions) && finite(c.active_s) && finite(c.margin_db)
      && Array.isArray(c.hours) && c.hours.length === 24
      && c.hours.every((/** @type {unknown} */ n) => Number.isSafeInteger(n));
    if (!valid) return null;
    channels.push({ frequencyHz: c.frequency_hz, channelHz: finite(c.channel_hz) ? c.channel_hz : c.frequency_hz,
      firstS: c.first_s, lastS: c.last_s, transmissions: c.transmissions, activeS: c.active_s, marginDb: c.margin_db,
      hours: c.hours.slice() });
  }
  return channels;
}

/**
 * A kept scan in a scans or scan message, or null when malformed.
 * @param {any} s
 * @returns {KeptScan | null}
 */
function decodeKeptScan(s) {
  /** @param {unknown} value */
  const finite = (value) => typeof value === 'number' && Number.isFinite(value);
  const valid = s !== null && typeof s === 'object' && Number.isSafeInteger(s.id) && typeof s.name === 'string'
    && finite(s.start_s) && (s.end_s === null || finite(s.end_s)) && finite(s.low_hz) && finite(s.high_hz)
    && typeof s.listen === 'boolean' && (s.passes_set === null || Number.isSafeInteger(s.passes_set))
    && Number.isSafeInteger(s.passes) && (s.ended === null || typeof s.ended === 'string');
  if (!valid) return null;
  return { id: s.id, name: s.name, startS: s.start_s, endS: s.end_s, lowHz: s.low_hz, highHz: s.high_hz,
    listen: s.listen, passesSet: s.passes_set, passes: s.passes, ended: s.ended,
    channels: Array.isArray(s.channels) ? s.channels.length : Number.isSafeInteger(s.channels) ? s.channels : 0 };
}

/**
 * Decode a scans message: the kept scans, the latest first. Returns null
 * when it holds no list, or a malformed scan.
 * @param {any} message  a parsed JSON message of type "scans"
 * @returns {KeptScan[] | null}
 */
export function decodeScans(message) {
  if (!Array.isArray(message.scans)) return null;
  const scans = message.scans.map(decodeKeptScan);
  return scans.every((/** @type {KeptScan | null} */ s) => s !== null) ? /** @type {KeptScan[]} */ (scans) : null;
}

/**
 * Decode a scan message: a kept scan with its channels. Returns null when
 * the scan or one of its channels is malformed.
 * @param {any} message  a parsed JSON message of type "scan"
 * @returns {KeptScanChannels | null}
 */
export function decodeScan(message) {
  const scan = decodeKeptScan(message);
  if (!scan || !Array.isArray(message.channels)) return null;
  /** @param {unknown} value */
  const finite = (value) => typeof value === 'number' && Number.isFinite(value);
  /** @type {KeptChannel[]} */
  const channels = [];
  for (const c of message.channels) {
    const valid = c !== null && typeof c === 'object' && finite(c.frequency_hz) && finite(c.first_s)
      && finite(c.last_s) && Number.isSafeInteger(c.searches) && finite(c.margin_db) && finite(c.open_s);
    if (!valid) return null;
    channels.push({ frequencyHz: c.frequency_hz, firstS: c.first_s, lastS: c.last_s, searches: c.searches,
      marginDb: c.margin_db, openS: c.open_s });
  }
  return { scan, channels };
}

/**
 * Decode a preferences message. Returns null unless its values are a JSON
 * object; values that are not numbers, true or false, texts or null are left
 * out.
 * @param {any} message  a parsed JSON message of type "preferences"
 * @returns {Preferences | null}
 */
export function decodePreferences(message) {
  const values = message.values;
  if (values === null || typeof values !== 'object' || Array.isArray(values)) return null;
  // fromEntries defines own properties: a "__proto__" entry cannot change the prototype.
  return Object.fromEntries(Object.entries(values).filter(([, value]) => value === null
    || typeof value === 'boolean' || typeof value === 'string'
    || (typeof value === 'number' && Number.isFinite(value))));
}

/**
 * Decode a recording state message. Returns null when a field is missing or
 * malformed, apart from the folders, which the engine sends this computer's
 * interfaces only: missing or malformed, they are null; and `iq`, which an
 * engine that records no I/Q leaves out: missing, it is null.
 * @param {any} message  a parsed JSON message of type "recording"
 * @returns {RecordingState | null}
 */
export function decodeRecording(message) {
  /** @param {unknown} value */
  const finite = (value) => typeof value === 'number' && Number.isFinite(value);
  /** @param {unknown} value */
  const textOrNull = (value) => (typeof value === 'string' ? value : null);
  const { audio, stopped } = message;
  const iq = message.iq === undefined ? null : message.iq;
  const validAudio = audio === null || (typeof audio === 'object' && (audio.file === null || typeof audio.file === 'string')
    && finite(audio.started) && finite(audio.frequency_hz) && typeof audio.mode === 'string'
    && (audio.rate_hz === null || finite(audio.rate_hz)) && finite(audio.seconds) && finite(audio.bytes));
  const validIq = iq === null || (typeof iq === 'object' && (iq.file === null || typeof iq.file === 'string')
    && finite(iq.started) && finite(iq.frequency_hz) && finite(iq.rate_hz) && iq.rate_hz > 0
    && finite(iq.seconds) && finite(iq.bytes));
  const validStop = stopped === null || (typeof stopped === 'object' && typeof stopped.kind === 'string'
    && typeof stopped.reason === 'string' && typeof stopped.detail === 'string');
  if (!validAudio || !validIq || !validStop) return null;
  return {
    audio: audio && {
      file: audio.file,
      startedS: audio.started,
      frequencyHz: audio.frequency_hz,
      mode: audio.mode,
      rateHz: audio.rate_hz,
      seconds: audio.seconds,
      bytes: audio.bytes,
    },
    iq: iq && {
      file: iq.file,
      startedS: iq.started,
      frequencyHz: iq.frequency_hz,
      rateHz: iq.rate_hz,
      seconds: iq.seconds,
      bytes: iq.bytes,
    },
    stopped: stopped && { kind: stopped.kind, reason: stopped.reason, detail: stopped.detail },
    folder: textOrNull(message.folder),
    defaultFolder: textOrNull(message.default_folder),
  };
}

/**
 * Decode a recordings message. Returns null when it holds no list, or holds
 * a malformed recording: an I/Q recording also needs its sample rate and its
 * metadata file, or null.
 * @param {any} message  a parsed JSON message of type "recordings"
 * @returns {RecordingList | null}
 */
export function decodeRecordings(message) {
  if (!Array.isArray(message.files)) return null;
  /** @param {unknown} value */
  const finite = (value) => typeof value === 'number' && Number.isFinite(value);
  /** @param {unknown} value */
  const sizeOrNull = (value) => value === null || (finite(value) && /** @type {number} */ (value) >= 0);
  /** @type {RecordingFile[]} */
  const files = [];
  for (const f of message.files) {
    const valid = f !== null && typeof f === 'object' && typeof f.name === 'string' && typeof f.kind === 'string'
      && finite(f.started)
      && (finite(f.frequency_hz) || ((f.kind === 'journal' || f.kind === 'image') && f.frequency_hz === null))
      && typeof f.mode === 'string'
      && sizeOrNull(f.bytes) && sizeOrNull(f.seconds) && typeof f.running === 'boolean'
      && (f.kind !== 'iq' || (finite(f.rate_hz) && f.rate_hz > 0 && (f.meta === null || typeof f.meta === 'string')));
    if (!valid) return null;
    const iq = f.kind === 'iq';
    files.push({ name: f.name, kind: f.kind, startedS: f.started, frequencyHz: f.frequency_hz, mode: f.mode,
      rateHz: iq ? f.rate_hz : null, meta: iq ? f.meta : null, bytes: f.bytes, seconds: f.seconds,
      running: f.running });
  }
  const valid = Number.isSafeInteger(message.more) && message.more >= 0 && sizeOrNull(message.free_bytes)
    && typeof message.problem === 'string';
  return valid ? { files, more: message.more, freeBytes: message.free_bytes, problem: message.problem } : null;
}

/**
 * Decode a storage message. Returns null when a field is missing or
 * malformed.
 * @param {any} message  a parsed JSON message of type "storage"
 * @returns {StorageState | null}
 */
export function decodeStorage(message) {
  const m = message;
  const valid = (m.directory === null || typeof m.directory === 'string') && typeof m.saving === 'boolean'
    && typeof m.problem === 'string';
  return valid ? { directory: m.directory, saving: m.saving, problem: m.problem } : null;
}

/**
 * Decode an update message. Returns null when a field is missing or
 * malformed.
 * @param {any} message  a parsed JSON message of type "update"
 * @returns {UpdateState | null}
 */
export function decodeUpdate(message) {
  const m = message;
  const valid = UPDATE_STATUSES.includes(m.status) && typeof m.version === 'string'
    && (m.latest === null || typeof m.latest === 'string') && typeof m.detail === 'string'
    && typeof m.check_at_start === 'boolean';
  return valid
    ? { status: m.status, version: m.version, latest: m.latest, detail: m.detail, checkAtStart: m.check_at_start }
    : null;
}

/**
 * Decode a problem report message. Returns null when a field is missing or
 * malformed.
 * @param {any} message  a parsed JSON message of type "report"
 * @returns {ProblemReport | null}
 */
export function decodeReport(message) {
  const valid = typeof message.text === 'string' && typeof message.issue_url === 'string';
  return valid ? { text: message.text, issueUrl: message.issue_url } : null;
}

/**
 * Decode a carrier measure message. Returns null when a field is missing or
 * malformed: a frequency comes without a reason, and a reason without a
 * frequency.
 * @param {any} message  a parsed JSON message of type "carrier"
 * @returns {CarrierMeasure | null}
 */
export function decodeCarrier(message) {
  const m = message;
  /** @param {unknown} value */
  const numberOrNull = (value) => value === null || (typeof value === 'number' && Number.isFinite(value));
  const valid = (m.id === null || Number.isSafeInteger(m.id)) && numberOrNull(m.frequency_hz)
    && numberOrNull(m.margin_db) && (m.reason === null || typeof m.reason === 'string')
    && (m.frequency_hz === null) === (m.reason !== null);
  return valid ? { id: m.id, frequencyHz: m.frequency_hz, marginDb: m.margin_db, reason: m.reason } : null;
}

/**
 * Decode a driver check message. Returns null when a field is missing or
 * malformed: a computation comes without a reason, and a reason without a
 * computation.
 * @param {any} message  a parsed JSON message of type "driver_pll"
 * @returns {DriverCheck | null}
 */
export function decodeDriverCheck(message) {
  const m = message;
  const found = m.driver_pll === null || (DRIVER_PLLS.includes(m.driver_pll) && m.driver_pll !== 'unknown');
  const valid = (m.id === null || Number.isSafeInteger(m.id)) && found
    && (m.previous === null || DRIVER_PLLS.includes(m.previous))
    && (m.reason === null || typeof m.reason === 'string') && (m.driver_pll === null) === (m.reason !== null);
  return valid ? { id: m.id, driverPll: m.driver_pll, previous: m.previous, reason: m.reason } : null;
}

/**
 * Decode a calibration state message. Returns null when a field is missing
 * or malformed: a carrier comes with a correction and without a reason, a
 * reason without either.
 * @param {any} message  a parsed JSON message of type "calibration"
 * @returns {CalibrationState | null}
 */
export function decodeCalibration(message) {
  /** @param {unknown} value */
  const numberOrNull = (value) => value === null || (typeof value === 'number' && Number.isFinite(value));
  /** @param {unknown} value */
  const textOrNull = (value) => value === null || typeof value === 'string';
  /** @param {any} r */
  const result = (r) => r !== null && typeof r === 'object' && Number.isSafeInteger(r.frequency_hz)
    && numberOrNull(r.carrier_hz) && numberOrNull(r.margin_db) && numberOrNull(r.ppm)
    && typeof r.agrees === 'boolean' && textOrNull(r.reason)
    && (r.carrier_hz === null) === (r.reason !== null) && (r.carrier_hz === null) === (r.ppm === null);
  const m = message, p = m.proposal;
  const proposal = p === null || (p !== null && typeof p === 'object' && typeof p.ppm === 'number'
    && Number.isFinite(p.ppm) && Number.isSafeInteger(p.stations) && p.stations >= 1);
  const valid = typeof m.running === 'boolean' && Array.isArray(m.stations)
    && m.stations.every((/** @type {unknown} */ f) => Number.isSafeInteger(f)) && Array.isArray(m.results)
    && m.results.every(result) && proposal && textOrNull(m.reason) && textOrNull(m.ended);
  if (!valid) return null;
  return {
    running: m.running,
    stations: m.stations.slice(),
    results: m.results.map((/** @type {any} */ r) => ({
      frequencyHz: r.frequency_hz, carrierHz: r.carrier_hz, marginDb: r.margin_db, ppm: r.ppm, agrees: r.agrees,
      reason: r.reason,
    })),
    proposal: p === null ? null : { ppm: p.ppm, stations: p.stations },
    reason: m.reason,
    ended: m.ended,
  };
}

/**
 * Decode a remote access message. Returns null when a field is missing or
 * malformed.
 * @param {any} message  a parsed JSON message of type "remote"
 * @returns {RemoteState | null}
 */
export function decodeRemote(message) {
  /** @param {unknown} value */
  const textOrNull = (value) => value === null || typeof value === 'string';
  /** @param {any} d */
  const device = (d) => d !== null && typeof d === 'object' && typeof d.id === 'string'
    && typeof d.label === 'string' && Number.isSafeInteger(d.paired) && Number.isSafeInteger(d.seen)
    && typeof d.connected === 'boolean';
  const m = message;
  const valid = typeof m.on === 'boolean' && Number.isSafeInteger(m.port) && Array.isArray(m.urls)
    && m.urls.every((/** @type {unknown} */ url) => typeof url === 'string') && textOrNull(m.code)
    && typeof m.blocked === 'boolean' && Array.isArray(m.devices) && m.devices.every(device)
    && textOrNull(m.fingerprint) && typeof m.problem === 'string';
  if (!valid) return null;
  return {
    on: m.on,
    port: m.port,
    urls: m.urls.slice(),
    code: m.code,
    blocked: m.blocked,
    devices: m.devices.map((/** @type {any} */ d) => (
      { id: d.id, label: d.label, pairedS: d.paired, seenS: d.seen, connected: d.connected })),
    fingerprint: m.fingerprint,
    problem: m.problem,
  };
}

/**
 * A radio's pass, or null when it holds none or it is malformed.
 * @param {any} given
 * @returns {RadioPass | null}
 */
function radioPass(given) {
  if (!given || typeof given !== 'object' || !Number.isInteger(given.number) || typeof given.name !== 'string'
    || !isFiniteNumber(given.rise_s) || !isFiniteNumber(given.set_s)) return null;
  return { number: given.number, name: given.name, riseS: given.rise_s, setS: given.set_s, byHand: given.by_hand === true };
}

/**
 * Decode a radios message. Returns null when a field is missing or
 * malformed, or when it does not hold the radio shown.
 * @param {any} message  a parsed JSON message of type "radios"
 * @returns {RadiosState | null}
 */
export function decodeRadios(message) {
  /** @param {unknown} value */
  const whole = (value) => Number.isInteger(value) && /** @type {number} */ (value) > 0;
  /** @param {unknown} value */
  const textOrNull = (value) => value === null || typeof value === 'string';
  /** @param {any} r */
  const radio = (r) => r !== null && typeof r === 'object' && whole(r.id) && typeof r.kind === 'string'
    && textOrNull(r.device) && textOrNull(r.tuner) && typeof r.status === 'string' && textOrNull(r.scan)
    && Array.isArray(r.recording) && r.recording.every((/** @type {unknown} */ kind) => typeof kind === 'string')
    && (r.centre_hz === undefined || r.centre_hz === null || Number.isFinite(r.centre_hz))
    && (r.plugins === undefined || (Array.isArray(r.plugins)
      && r.plugins.every((/** @type {unknown} */ id) => typeof id === 'string')))
    && (r.reserved === undefined || textOrNull(r.reserved));
  const m = message;
  if (!Array.isArray(m.radios) || !m.radios.length || !m.radios.every(radio) || !whole(m.shown) || !whole(m.max)) return null;
  if (!m.radios.some((/** @type {any} */ r) => r.id === m.shown)) return null;
  const naming = m.names !== undefined;
  if (naming && (m.names === null || typeof m.names !== 'object' || Array.isArray(m.names)
    || !Object.values(m.names).every((name) => typeof name === 'string'))) return null;
  return {
    radios: m.radios.map((/** @type {any} */ r) => ({ id: r.id, kind: r.kind, device: r.device, tuner: r.tuner,
      status: r.status, scan: r.scan, recording: r.recording.slice(), centreHz: r.centre_hz ?? null,
      plugins: r.plugins ? r.plugins.slice() : [], reserved: r.reserved ?? null, pass: radioPass(r.pass) })),
    shown: m.shown,
    max: m.max,
    names: naming ? { ...m.names } : {},
    naming,
  };
}

/**
 * Decode a SoapySDR devices message. Returns null when a field is missing
 * or malformed.
 * @param {any} message  a parsed JSON message of type "devices"
 * @returns {DevicesState | null}
 */
export function decodeDevices(message) {
  /** @param {unknown} value */
  const text = (value) => typeof value === 'string';
  /** @param {any} d */
  const device = (d) => d !== null && typeof d === 'object' && text(d.driver) && d.driver !== '' && text(d.serial)
    && text(d.label) && typeof d.in_use === 'boolean';
  const m = message;
  const valid = DEVICE_SEARCHES.includes(m.search) && text(m.detail) && Array.isArray(m.drivers)
    && m.drivers.every(text) && Array.isArray(m.devices) && m.devices.every(device)
    && typeof m.chosen === 'boolean' && (m.args === null || text(m.args));
  if (!valid) return null;
  return {
    search: m.search,
    detail: m.detail,
    drivers: m.drivers.slice(),
    devices: m.devices.map((/** @type {any} */ d) => ({ driver: d.driver, serial: d.serial, label: d.label, inUse: d.in_use })),
    chosen: m.chosen,
    args: m.args,
  };
}

/**
 * Decode an RTL-SDR receivers message. Returns null when a field is
 * missing or malformed.
 * @param {any} message  a parsed JSON message of type "rtl_devices"
 * @returns {RtlDevicesState | null}
 */
export function decodeRtlDevices(message) {
  /** @param {unknown} value */
  const text = (value) => typeof value === 'string';
  /** @param {any} d */
  const device = (d) => d !== null && typeof d === 'object' && (d.device === null || (text(d.device) && d.device !== ''))
    && text(d.name) && text(d.manufacturer) && Array.isArray(d.drivers) && d.drivers.every(text)
    && typeof d.shared === 'boolean' && typeof d.reads_as_index === 'boolean' && typeof d.in_use === 'boolean' && typeof d.found === 'boolean';
  const m = message;
  if (!['sysfs', 'unavailable'].includes(m.listing) || !Array.isArray(m.devices) || !m.devices.every(device)) return null;
  return {
    listing: m.listing,
    devices: m.devices.map((/** @type {any} */ d) => ({ device: d.device, name: d.name, manufacturer: d.manufacturer,
      drivers: d.drivers.slice(), shared: d.shared, readsAsIndex: d.reads_as_index, inUse: d.in_use,
      radio: Number.isInteger(d.radio) && d.radio > 0 ? d.radio : null, found: d.found })),
  };
}

/**
 * The fields of a bookmark command, named as the engine names them.
 * @param {BookmarkFields} fields
 */
function bookmarkFields(fields) {
  /** @type {Record<string, string | number | boolean | null>} */
  const message = {};
  if (fields.frequencyHz !== undefined) message.frequency_hz = fields.frequencyHz;
  if (fields.name !== undefined) message.name = fields.name;
  if (fields.mode !== undefined) message.mode = fields.mode;
  if (fields.scan !== undefined) message.scan = fields.scan;
  if (fields.category !== undefined) message.category = fields.category;
  return message;
}

/** The address of the stream on the server that served this page. */
function streamUrl() {
  const scheme = location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${scheme}//${location.host}/stream`;
}

/** One WebSocket to the engine at a time, opened again after each disconnection. */
export class EngineStream {
  /** @type {StreamHandlers} */
  #handlers;
  #url;
  /** @type {WebSocket | null} */
  #socket = null;
  #running = false;
  #greeted = false;
  #incompatible = false;
  #remote = false;        // the engine serves this interface through remote access
  #version = '';          // the Radiolack that runs, as its last hello said: '' from an older engine
  /** @type {string[]} */
  #scanners = [];         // the scanners the engine runs, as its last hello listed them
  /** @type {string[]} */
  #recordings = [];       // what the engine records, as its last hello listed it
  /** @type {string[]} */
  #measures = [];         // what the engine measures, as its last hello listed it
  /** @type {string[]} */
  #listings = [];         // the receivers the engine lists, as its last hello listed them
  #severalRadios = false; // the engine runs several radios, as its last hello said by listing them
  /** @type {string[]} */
  #spectra = [];          // the spectra the engine sends when asked, as its last hello listed them
  /** @type {BandPlanChoice[]} */
  #bandPlans = [];        // the band plans the engine offers, as its last hello listed them
  /** @type {PluginEntry[]} */
  #plugins = [];          // the plugins the engine offers, as its last hello listed them
  #transmit = false;      // transmission's gate, as the last hello said: false unless it says true
  /** @type {VoiceDefaults | null} */
  #voice = null;          // the voice's settings at their defaults, as the last hello gave them
  /** @type {number | null} */
  #shownRadio = null;     // the radio this interface shows, as the last radios message said
  #remoteOff = false;     // the computer turned remote access off: retrying until it is on again
  #retryMs = RETRY_FIRST_MS;
  #timer = 0;
  #audio = false;         // this interface wants audio
  #fine = false;          // this interface wants the fine spectrum
  #lastChangeId = 0;      // ids of demodulation changes, counted for the whole page
  #awaitedId = 0;         // the last one sent on this connection: older echoes are stale

  /**
   * @param {StreamHandlers} handlers
   * @param {string} [url]
   */
  constructor(handlers, url = streamUrl()) {
    this.#handlers = handlers;
    this.#url = url;
  }

  /**
   * Whether the engine serves this interface through remote access, as its
   * last hello said: it then sends neither the storage, update nor remote
   * access state, and refuses their changes.
   */
  get remote() {
    return this.#remote;
  }

  /**
   * The version of the Radiolack that runs, as its last hello said, on every
   * interface; '' before the first hello, or from an engine older than About.
   */
  get version() {
    return this.#version;
  }

  /**
   * The scanners the engine runs, as its last hello listed them, such as
   * "peaks" and "memory": an older engine runs fewer, or none.
   * @returns {string[]}
   */
  get scanners() {
    return this.#scanners.slice();
  }

  /**
   * What the engine records, as its last hello listed it, such as "audio"
   * and "iq": an older engine records less, or nothing.
   * @returns {string[]}
   */
  get recordings() {
    return this.#recordings.slice();
  }

  /**
   * What the engine measures when an interface asks, as its last hello
   * listed it, such as "carrier": an older engine measures nothing.
   * @returns {string[]}
   */
  get measures() {
    return this.#measures.slice();
  }

  /**
   * The receivers that the engine lists when an interface asks, as its
   * last hello listed them: "rtl_sdr", those plugged into the computer;
   * an older engine lists none.
   * @returns {string[]}
   */
  get listings() {
    return this.#listings.slice();
  }

  /**
   * Whether the engine runs several radios, as its last hello said by
   * listing them: an older engine has one.
   * @returns {boolean}
   */
  get severalRadios() {
    return this.#severalRadios;
  }

  /**
   * The spectra the engine sends besides the spectrum frames when an
   * interface asks, as its last hello listed them, such as "fine": an
   * older engine sends none.
   * @returns {string[]}
   */
  get spectra() {
    return this.#spectra.slice();
  }

  /**
   * The band plans the engine offers, as its last hello listed them: none
   * from an engine older than the choice of plan, which uses Europe's.
   * @returns {BandPlanChoice[]}
   */
  get bandPlans() {
    return this.#bandPlans.map((choice) => ({ ...choice }));
  }

  /**
   * The plugins the engine offers, as its last hello listed them: none from
   * an engine older than the plugins.
   * @returns {PluginEntry[]}
   */
  get plugins() {
    return this.#plugins.map((plugin) => ({ ...plugin }));
  }

  /**
   * Transmission's gate, as the last hello said: false before the first
   * hello, from an engine older than the field and while Radiolack does
   * not transmit, which is always so far.
   */
  get transmit() {
    return this.#transmit;
  }

  /**
   * The voice's settings at their defaults, as the last hello gave them;
   * null before it, or from an engine older than the voice.
   * @returns {VoiceDefaults | null}
   */
  get voice() {
    return this.#voice;
  }

  /**
   * Send a block of the voice's audio, a binary message of kind 4
   * (voicecapture.js): nothing while the gate is shut, which it always is
   * so far, nor without a connection; returns whether it went.
   * @param {ArrayBuffer} block
   */
  sendVoiceAudio(block) {
    if (!this.#transmit) return false;
    const socket = this.#socket;
    if (!socket || socket.readyState !== WebSocket.OPEN || !this.#greeted) return false;
    socket.send(block);
    return true;
  }

  /** Connect, unless already connected or connecting. */
  start() {
    if (this.#running) return;
    this.#running = true;
    this.#incompatible = false;
    this.#retryMs = RETRY_FIRST_MS;
    this.#handlers.onState('connecting');
    this.#connect();
  }

  /**
   * Ask the engine to change source settings. Every interface then receives
   * the new state, or this one an error. Returns false, sending nothing,
   * when the stream is not open.
   * @param {SourceChanges} changes
   * @returns {boolean}
   */
  sendSource(changes) {
    /** @type {Record<string, string | number | boolean | null | Record<string, DeviceValue>>} */
    const message = { type: 'source' };
    if (changes.kind !== undefined) message.kind = changes.kind;
    if (changes.address !== undefined) message.address = changes.address;
    if (changes.centreHz !== undefined) message.centre_hz = changes.centreHz;
    if (changes.rateHz !== undefined) message.sample_rate_hz = changes.rateHz;
    if (changes.gainDb !== undefined) message.gain_db = changes.gainDb;
    if (changes.stageGainsDb !== undefined) message.stage_gains_db = changes.stageGainsDb;
    if (changes.antenna !== undefined) message.antenna = changes.antenna;
    if (changes.deviceSettings !== undefined) message.device_settings = changes.deviceSettings;
    if (changes.ppm !== undefined) message.ppm = changes.ppm;
    if (changes.hfInput !== undefined) message.hf_input = changes.hfInput;
    if (changes.rtlAgc !== undefined) message.rtl_agc = changes.rtlAgc;
    if (changes.biasTee !== undefined) message.bias_tee = changes.biasTee;
    if (changes.converter !== undefined) message.converter = changes.converter;
    if (changes.converterLoHz !== undefined) message.converter_lo_hz = changes.converterLoHz;
    if (changes.driverPll !== undefined) message.driver_pll = changes.driverPll;
    if (changes.dcRemoval !== undefined) message.dc_removal = changes.dcRemoval;
    return this.#send(message);
  }

  /**
   * Ask the engine to change demodulation settings. Every interface then
   * receives the new settings; until they include this change, this
   * interface ignores older settings, which would undo it on screen.
   * Returns false, sending nothing, when the stream is not open.
   * @param {DemodChanges} changes
   * @returns {boolean}
   */
  sendDemod(changes) {
    /** @type {Record<string, string | number | boolean | null>} */
    const message = { type: 'demod', id: this.#lastChangeId + 1 };
    if (changes.frequencyHz !== undefined) message.frequency_hz = changes.frequencyHz;
    if (changes.mode !== undefined) message.mode = changes.mode;
    if (changes.bandwidthHz !== undefined) message.bandwidth_hz = changes.bandwidthHz;
    if (changes.squelchDb !== undefined) message.squelch_db = changes.squelchDb;
    if (changes.squelchAuto !== undefined) message.squelch_auto = changes.squelchAuto;
    if (changes.notch !== undefined) message.notch = changes.notch;
    if (changes.blanker !== undefined) message.blanker = changes.blanker;
    if (changes.drmService !== undefined) message.drm_service = changes.drmService;
    if (!this.#send(message)) return false;
    this.#lastChangeId += 1;
    this.#awaitedId = this.#lastChangeId;
    return true;
  }

  /**
   * Ask the engine to use another band plan, one of `bandPlans`, for every
   * interface (`onBandPlan`). Returns false, sending nothing, when the
   * stream is not open or the engine does not offer that plan.
   * @param {string} plan
   * @returns {boolean}
   */
  setBandPlan(plan) {
    if (!this.#bandPlans.some((choice) => choice.id === plan)) return false;
    return this.#send({ type: 'band_plan', plan });
  }

  /**
   * Ask the engine to set the antenna's position, or to forget it with
   * null, for every interface (`onAntennaPosition`). Only this computer's
   * interfaces may: the engine refuses a remote device's. Returns false,
   * sending nothing, when the stream is not open.
   * @param {AntennaPosition | null} position
   * @returns {boolean}
   */
  setAntennaPosition(position) {
    return this.#send({ type: 'antenna_position', latitude: position ? position.latitude : null,
      longitude: position ? position.longitude : null });
  }

  /**
   * Ask the engine to give a plugin's entity a name, by the key that the
   * plugin gives its name, or to forget it with "", for every interface
   * (`onEntityNames`). Returns false, sending nothing, when the stream is
   * not open.
   * @param {string} plugin
   * @param {string} key  the entity's `name_key` field
   * @param {string} name
   * @returns {boolean}
   */
  setEntityName(plugin, key, name) {
    return this.#send({ type: 'entity_names', plugin, key, name });
  }

  /**
   * Ask the engine to add, replace or remove a key typed for LoRa, which it
   * takes from this computer alone; every interface then hears their names
   * (`onLoraKeys`). Returns false, sending nothing, when the stream is not
   * open.
   * @param {Record<string, unknown>} change  `add`, `replace` and `with`, or `remove`
   * @returns {boolean}
   */
  changeLoraKeys(change) {
    return this.#send({ type: 'lora_keys', ...change });
  }

  /**
   * Change the schedule, for every interface (`onSchedule`), one change at
   * a time, as the schedule message takes it: `auto`, a satellite ticked
   * or changed, `untick`, a satellite's number, or `pass`, a pass skipped
   * (`on` false) or scheduled. Returns false, sending nothing, when the
   * stream is not open.
   * @param {{auto: {number: number, radio?: number, min_elevation_deg?: number, frequency_hz?: number | null,
   *   record_audio?: boolean}} | {untick: number} | {pass: {number: number, rise_s: number, on: boolean}}} change
   * @returns {boolean}
   */
  schedule(change) {
    return this.#send({ type: 'schedule', ...change });
  }

  /**
   * Ask the engine to follow a satellite on the radio shown, on one of its
   * downlinks, the engine's default when null, with an offset; every
   * interface then gets the follow state, or this one an error saying why
   * not. Returns false, sending nothing, when the stream is not open.
   * @param {number} number
   * @param {number | null} frequencyHz
   * @param {number} [offsetHz]
   * @returns {boolean}
   */
  follow(number, frequencyHz, offsetHz = 0) {
    /** @type {Record<string, number>} */
    const command = { number, offset_hz: Math.round(offsetHz) };
    if (frequencyHz !== null) command.frequency_hz = frequencyHz;
    return this.#send({ type: 'follow', ...command });
  }

  /**
   * Change the offset of the Follow under way, within ±50 kHz.
   * @param {number} offsetHz
   * @returns {boolean}
   */
  followOffset(offsetHz) {
    return this.#send({ type: 'follow', offset_hz: Math.round(offsetHz) });
  }

  /**
   * Stop the Follow under way on the radio shown.
   * @returns {boolean}
   */
  stopFollow() {
    return this.#send({ type: 'follow', number: null });
  }

  /**
   * Add, change or remove one of the user's satellites, for every
   * interface (the satellites message), as the satellite message takes
   * them: `add` with the number, the name and the frequencies, `change`
   * with the number and what changes, `remove` with the number alone.
   * Returns false, sending nothing, when the stream is not open.
   * @param {{action: 'add' | 'change' | 'remove', number: number, name?: string,
   *   frequencies?: Record<string, unknown>[]}} command
   * @returns {boolean}
   */
  sendSatellite(command) {
    return this.#send({ type: 'satellite', ...command });
  }

  /**
   * Ask the engine to import the satellites' orbital elements from a file
   * of this computer, its full path, `~` standing for the home folder:
   * this interface then gets the outcome, or an error. This computer's
   * interfaces only.
   * @param {string} path
   * @returns {boolean}
   */
  importElements(path) {
    return this.#send({ type: 'satellite_elements', path });
  }

  /**
   * Turn CelesTrak's option on or off, for every interface (the
   * satellites message). This computer's interfaces only.
   * @param {boolean} on
   * @returns {boolean}
   */
  setCelestrak(on) {
    return this.#send({ type: 'satellite_elements', celestrak: on });
  }

  /**
   * Ask the engine to choose the background of ``plugin``'s map, for every
   * interface (`onMapTiles`): `none`, `osm`, `custom`, with a custom
   * server's address and attribution, or `file`, with a tile file's path,
   * which replace those kept for every map, or without them to use those
   * kept. The engine reads a tile file first: this interface then gets the
   * state, or an error. Only this computer's interfaces may: the engine
   * refuses a remote device's. Returns false, sending nothing, when the
   * stream is not open.
   * @param {string} plugin
   * @param {'none' | 'osm' | 'satellite' | 'custom' | 'file'} source
   * @param {{url?: string, attribution?: string, file?: string}} [given]
   * @returns {boolean}
   */
  setMapTiles(plugin, source, given = {}) {
    /** @type {Record<string, string>} */
    const command = { type: 'map_tiles', plugin, source };
    if (given.url !== undefined && given.attribution !== undefined) {
      command.custom_url = given.url;
      command.custom_attribution = given.attribution;
    }
    if (given.file !== undefined) command.file = given.file;
    return this.#send(command);
  }

  /**
   * Ask the engine to add a bookmark. Every interface then receives the
   * bookmarks, or this one an error. Returns false, sending nothing, when
   * the stream is not open.
   * @param {{frequencyHz: number, name: string, mode: string, scan?: boolean}} bookmark
   * @returns {boolean}
   */
  addBookmark(bookmark) {
    return this.#send({ type: 'bookmark', action: 'add', ...bookmarkFields(bookmark) });
  }

  /**
   * Ask the engine to change some fields of a bookmark, as `addBookmark`.
   * @param {number} id
   * @param {BookmarkFields} changes
   * @returns {boolean}
   */
  changeBookmark(id, changes) {
    return this.#send({ type: 'bookmark', action: 'change', id, ...bookmarkFields(changes) });
  }

  /**
   * Ask the engine to remove a bookmark, as `addBookmark`.
   * @param {number} id
   * @returns {boolean}
   */
  removeBookmark(id) {
    return this.#send({ type: 'bookmark', action: 'remove', id });
  }

  /**
   * Ask the engine to set the category, the scan or both of several
   * bookmarks at once, as `addBookmark`.
   * @param {number[]} ids
   * @param {{ category?: number | null, scan?: boolean }} changes
   * @returns {boolean}
   */
  changeBookmarks(ids, changes) {
    return this.#send({ type: 'bookmark', action: 'change', ids, ...bookmarkFields(changes) });
  }

  /**
   * Ask the engine to make a category, as `addBookmark`.
   * @param {string} name
   * @returns {boolean}
   */
  addCategory(name) {
    return this.#send({ type: 'bookmark', action: 'add_category', name });
  }

  /**
   * Ask the engine to rename a category, as `addBookmark`.
   * @param {number} id
   * @param {string} name
   * @returns {boolean}
   */
  renameCategory(id, name) {
    return this.#send({ type: 'bookmark', action: 'rename_category', id, name });
  }

  /**
   * Ask the engine to remove a category, its bookmarks becoming
   * uncategorized, as `addBookmark`.
   * @param {number} id
   * @returns {boolean}
   */
  removeCategory(id) {
    return this.#send({ type: 'bookmark', action: 'remove_category', id });
  }

  /**
   * Change the engine's scanner settings: every interface then receives the
   * scanner state, or this one an error. Returns false, sending nothing,
   * when the stream is not open.
   * @param {ScannerChanges} changes
   * @returns {boolean}
   */
  setScanner(changes) {
    /** @type {Record<string, boolean | number | null>} */
    const message = {};
    if (changes.detection !== undefined) message.detection = changes.detection;
    if (changes.thresholdDb !== undefined) message.threshold_db = changes.thresholdDb;
    if (changes.resumeS !== undefined) message.resume_s = changes.resumeS;
    if (changes.listenS !== undefined) message.listen_s = changes.listenS;
    if (changes.sweepLowHz !== undefined) message.sweep_low_hz = changes.sweepLowHz;
    if (changes.sweepHighHz !== undefined) message.sweep_high_hz = changes.sweepHighHz;
    if (changes.sweepWindowS !== undefined) message.sweep_window_s = changes.sweepWindowS;
    if (changes.sweepListen !== undefined) message.sweep_listen = changes.sweepListen;
    if (changes.sweepPasses !== undefined) message.sweep_passes = changes.sweepPasses;
    return this.#send({ type: 'scanner', ...message });
  }

  /**
   * Start a scan, the memory scan ("memory"), the range scan ("sweep") or
   * the range scan over the current window, stopping to listen ("signals"),
   * or stop the scan that runs (null): every
   * interface then receives the scanner state, or this one an error, such as
   * when no ticked bookmark lies in the receiver's span, when the receiver
   * does not tune, or when detection is off. A range scan keeps `name`,
   * or, without one, its range and start. Returns false, sending nothing,
   * when the stream is not open.
   * @param {'memory' | 'sweep' | 'signals' | null} scan
   * @param {string} [name]
   * @returns {boolean}
   */
  setScan(scan, name) {
    return this.#send(name ? { type: 'scanner', scan, name } : { type: 'scanner', scan });
  }

  /**
   * Ask the engine to ignore a frequency: its signals leave the list, for
   * every interface, and stay out of it. Returns false, sending nothing,
   * when the stream is not open.
   * @param {number} frequencyHz
   * @returns {boolean}
   */
  ignoreFrequency(frequencyHz) {
    return this.#send({ type: 'scanner', ignore: frequencyHz });
  }

  /**
   * Ask the engine to ignore no frequency any more, as `ignoreFrequency`.
   * @returns {boolean}
   */
  restoreIgnored() {
    return this.#send({ type: 'scanner', restore: true });
  }

  /**
   * Ask the engine for the channels where it found signals, which come to
   * this interface only (`onObservations`). Returns false, sending nothing,
   * when the stream is not open.
   * @returns {boolean}
   */
  askObservations() {
    return this.#send({ type: 'observations' });
  }

  /**
   * Ask the engine to forget the channel within 1.5 kHz of a frequency, for
   * every interface; this one then receives the channels left. Returns
   * false, sending nothing, when the stream is not open.
   * @param {number} frequencyHz
   * @returns {boolean}
   */
  clearObservation(frequencyHz) {
    return this.#send({ type: 'observations', clear: frequencyHz });
  }

  /**
   * Ask the engine to forget every channel, as `clearObservation`.
   * @returns {boolean}
   */
  clearObservations() {
    return this.#send({ type: 'observations', clear_all: true });
  }

  /**
   * Ask the engine for a kept scan's channels, which come to this interface
   * only (`onScan`), or an error once deleted. Returns false, sending
   * nothing, when the stream is not open.
   * @param {number} id
   * @returns {boolean}
   */
  askScan(id) {
    return this.#send({ type: 'scans', get: id });
  }

  /**
   * Rename a kept scan: every interface then receives the kept scans
   * (`onScans`), or this one an error. Returns false, sending nothing, when
   * the stream is not open.
   * @param {number} id
   * @param {string} name
   * @returns {boolean}
   */
  renameScan(id, name) {
    return this.#send({ type: 'scans', rename: id, name });
  }

  /**
   * Forget a kept scan, not the one that runs, for every interface, as
   * `renameScan`.
   * @param {number} id
   * @returns {boolean}
   */
  deleteScan(id) {
    return this.#send({ type: 'scans', delete: id });
  }

  /**
   * Forget every kept scan but the one that runs, as `renameScan`.
   * @returns {boolean}
   */
  clearScans() {
    return this.#send({ type: 'scans', clear_all: true });
  }

  /**
   * Give the engine this interface's preferences, which the next interfaces
   * of this computer, or of this device through remote access, start with;
   * open interfaces keep theirs. Returns false, sending nothing, when the
   * stream is not open.
   * @param {Preferences} values
   * @returns {boolean}
   */
  savePreferences(values) {
    return this.#send({ type: 'preferences', values });
  }

  /**
   * Start recording the audio (true), unless an audio recording runs, or
   * stop it (false): every interface then receives the recording state, or
   * this one an error, such as on the simulated band. Returns false, sending
   * nothing, when the stream is not open.
   * @param {boolean} on
   * @returns {boolean}
   */
  setRecording(on) {
    return this.#send({ type: 'recording', audio: on });
  }

  /**
   * Start recording the receiver's raw I/Q (true), unless an I/Q recording
   * runs, or stop it (false), as `setRecording` does for the audio.
   * @param {boolean} on
   * @returns {boolean}
   */
  setIqRecording(on) {
    return this.#send({ type: 'recording', iq: on });
  }

  /**
   * Choose the folder the recordings go to, a full path, "~" standing for
   * the home folder, or null for the default one: the engine checks it, then
   * this computer's interfaces receive the recording state, or this one an
   * error. Not while a recording runs, nor on a device that remote access
   * serves. Returns false, sending nothing, when the stream is not open.
   * @param {string | null} folder
   * @returns {boolean}
   */
  setRecordingFolder(folder) {
    return this.#send({ type: 'recording', folder });
  }

  /**
   * Ask the engine for the recordings of its folder, which come to this
   * interface only (`onRecordings`). Returns false, sending nothing, when the
   * stream is not open.
   * @returns {boolean}
   */
  askRecordings() {
    return this.#send({ type: 'recordings' });
  }

  /**
   * Ask the engine to delete a recording, unless it runs, with an I/Q
   * recording's metadata; this interface then receives the recordings left,
   * or an error. Returns false, sending nothing, when the stream is not open.
   * @param {string} name  the recording's file, as the list names it
   * @returns {boolean}
   */
  deleteRecording(name) {
    return this.#send({ type: 'recordings', delete: name });
  }

  /**
   * Ask the engine to check for a newer Radiolack now, unless a check is
   * running: every interface receives the update state as it changes.
   * Returns false, sending nothing, when the stream is not open.
   * @returns {boolean}
   */
  checkUpdates() {
    return this.#send({ type: 'update', check: true });
  }

  /**
   * Turn the engine's update check at start on or off, for the next starts.
   * Returns false, sending nothing, when the stream is not open.
   * @param {boolean} on
   * @returns {boolean}
   */
  setCheckAtStart(on) {
    return this.#send({ type: 'update', check_at_start: on });
  }

  /**
   * Ask the engine for a problem report, which comes to this interface only
   * (`onReport`), with what this interface tells of itself: a line of text,
   * of 300 characters at most. Returns false, sending nothing, when the
   * stream is not open.
   * @param {string} page
   * @returns {boolean}
   */
  askReport(page) {
    return this.#send({ type: 'report', page });
  }

  /**
   * Ask the engine for a DRM station's Journaline page: the object `page`
   * of the service `service`, which the demodulation state's
   * `drm.journaline` lists. The answer comes to this interface only
   * (`onDrmPage`). Returns false, sending nothing, when the stream is not
   * open.
   * @param {number} service
   * @param {number} page
   * @returns {boolean}
   */
  askDrmPage(service, page) {
    return this.#send({ type: 'drm', service, page });
  }

  /**
   * Ask the engine for the image that a DRM station's slideshow shows, of
   * the service `service`, which the demodulation state's `drm.slideshow`
   * lists. The answer comes to this interface only (`onDrmSlide`). Returns
   * false, sending nothing, when the stream is not open.
   * @param {number} service
   * @returns {boolean}
   */
  askDrmSlide(service) {
    return this.#send({ type: 'drm', service, slide: true });
  }

  /**
   * Ask the engine to measure the carrier at the VFO: the result comes to
   * this interface only (`onCarrier`), about two seconds later, with `id`.
   * Asking again before it comes waits for the same measure, with the new
   * id. Returns false, sending nothing, when the stream is not open.
   * @param {number} id  a whole number from 1
   * @returns {boolean}
   */
  measureCarrier(id) {
    return this.#send({ type: 'carrier', action: 'measure', id });
  }

  /**
   * Ask the engine to check which computation the rtl-sdr driver follows,
   * on the carrier at the VFO: the receiver moves for about ten seconds, and
   * the result comes to this interface only (`onDriverCheck`), with `id`.
   * Asking while a check runs waits for that one. Returns false, sending
   * nothing, when the stream is not open.
   * @param {number} id  a whole number from 1
   * @returns {boolean}
   */
  identifyDriver(id) {
    return this.#send({ type: 'carrier', action: 'identify', id });
  }

  /**
   * Start the automatic calibration, or stop the one that runs, for every
   * interface (`onCalibration`); a refusal comes as an error. Returns
   * false, sending nothing, when the stream is not open or the engine's
   * hello does not list `calibration` among its measures.
   * @param {'start' | 'stop'} action
   * @returns {boolean}
   */
  calibrate(action) {
    if (!this.#measures.includes('calibration')) return false;
    return this.#send({ type: 'calibration', action });
  }

  /**
   * Turn remote access on or off: this computer's interfaces receive its
   * state as it changes, which says why it could not turn on. Returns false,
   * sending nothing, when the stream is not open.
   * @param {boolean} on
   * @returns {boolean}
   */
  setRemoteAccess(on) {
    return this.#send({ type: 'remote', on });
  }

  /**
   * Change the port remote access listens on, while it is off. Returns
   * false, sending nothing, when the stream is not open.
   * @param {number} port
   * @returns {boolean}
   */
  setRemotePort(port) {
    return this.#send({ type: 'remote', port });
  }

  /**
   * Make a new access code: every paired device is forgotten and must enter
   * it. Returns false, sending nothing, when the stream is not open.
   * @returns {boolean}
   */
  renewRemoteCode() {
    return this.#send({ type: 'remote', new_code: true });
  }

  /**
   * Forget a paired device, which must enter the code again. Returns false,
   * sending nothing, when the stream is not open.
   * @param {string} id
   * @returns {boolean}
   */
  forgetRemoteDevice(id) {
    return this.#send({ type: 'remote', forget: id });
  }

  /**
   * Ask the engine to search for SoapySDR devices, unless a search runs:
   * every interface receives the devices state as it changes. This
   * computer's interfaces only. Returns false, sending nothing, when the
   * stream is not open.
   * @returns {boolean}
   */
  searchDevices() {
    return this.#send({ type: 'devices', search: true });
  }

  /**
   * Ask the engine to read a SoapySDR device that its search found, by its
   * driver and serial number, in place of the source in use: every
   * interface then receives the new source state, or this one an error.
   * Returns false, sending nothing, when the stream is not open.
   * @param {string} driver
   * @param {string} serial
   * @returns {boolean}
   */
  chooseDevice(driver, serial) {
    return this.#send({ type: 'devices', choose: { driver, serial } });
  }

  /**
   * Ask the engine for the RTL-SDR receivers plugged into the computer,
   * which it reads now: this interface alone receives them. Returns false,
   * sending nothing, when the stream is not open or the engine lists none.
   * @returns {boolean}
   */
  listRtlDevices() {
    if (!this.#listings.includes('rtl_sdr')) return false;
    return this.#send({ type: 'rtl_devices', list: true });
  }

  /**
   * Ask the engine to read the RTL-SDR receiver plugged in with this serial
   * number in place of the source in use: every interface then receives
   * the new source state, and this one the receivers again, or an error.
   * Returns false, sending nothing, when the stream is not open or the
   * engine lists none.
   * @param {string} serial
   * @returns {boolean}
   */
  chooseRtlDevice(serial) {
    if (!this.#listings.includes('rtl_sdr')) return false;
    return this.#send({ type: 'rtl_devices', choose: serial });
  }

  /**
   * Show the radio with this id: this interface then receives its states,
   * its frames, its audio and its fine frames if it asked for them, and the
   * radios again, or an error. Returns false, sending nothing, when the
   * stream is not open or the engine runs one radio.
   * @param {number} id
   * @returns {boolean}
   */
  showRadio(id) {
    if (!this.#severalRadios) return false;
    return this.#send({ type: 'radio', id });
  }

  /**
   * Add a radio reading this source, as the radio message's `add` takes
   * it, such as {kind: "rtl_sdr", device: "59196661"}: this interface then
   * shows it, or receives an error.
   * @param {Record<string, string>} source
   * @returns {boolean}
   */
  addRadio(source) {
    if (!this.#severalRadios) return false;
    return this.#send({ type: 'radio', add: source });
  }

  /**
   * Remove the radio with this id: its scan and recordings stop, its
   * receiver is released, and the interfaces that showed it show the first.
   * @param {number} id
   * @returns {boolean}
   */
  removeRadio(id) {
    if (!this.#severalRadios) return false;
    return this.#send({ type: 'radio', remove: id });
  }

  /**
   * Give the device that the radio with this id reads a name, or forget
   * its name with "": every interface receives the radios again, with the
   * names, or this one an error.
   * @param {number} id
   * @param {string} name
   * @returns {boolean}
   */
  renameDevice(id, name) {
    if (!this.#severalRadios) return false;
    return this.#send({ type: 'radio', rename: { id, name } });
  }

  /**
   * Let the receiver of the radio with this id go from the plugin that
   * holds it, which runs on: every interface receives the radios again,
   * and that radio's states, or this one an error. Sends nothing to an
   * engine whose hello lists no plugin that reserves, older than the
   * message's `release`.
   * @param {number} id
   * @returns {boolean}
   */
  releaseRadio(id) {
    if (!this.#severalRadios || !this.#plugins.some((plugin) => plugin.reserves)) return false;
    return this.#send({ type: 'radio', release: id });
  }

  /**
   * Start or stop a plugin of the radio shown, reserve its receiver for it
   * or let it go, change its settings, start or stop saving its journal or
   * its channel's I/Q (`channel_iq`), start it on an I/Q recording of the
   * folder (`recording`, with `run`, this computer's interfaces only), or
   * turn its local outputs on or off or move them, this computer's
   * interfaces only, as the plugin message takes them: every interface
   * receives the plugins state again, or this one an error; or ask for one
   * of its images (`image`, its number), which comes to this interface
   * alone, in one of its views (`view`, a Meteor-M pass's), or save one
   * into the recordings folder (`save`), or shift and straighten one, a
   * weather chart, for every interface (`adjust`), each alone.
   * Sends nothing to an engine without plugins.
   * @param {string} id
   * @param {{run?: boolean, reserve?: boolean, journal?: boolean, channel_iq?: boolean, recording?: string,
   *   settings?: Record<string, boolean | string | number>,
   *   outputs?: Record<string, {on?: boolean, port?: number}>, image?: number, view?: string, save?: number,
   *   adjust?: {key: string, shift: number, slant_ppm: number}}} changes
   * @returns {boolean}
   */
  sendPlugin(id, changes) {
    if (!this.#plugins.some((plugin) => plugin.id === id)) return false;
    return this.#send({ type: 'plugin', id, ...changes });
  }

  /**
   * Ask the engine to read the SoapySDR device that device arguments name,
   * such as "driver=rtlsdr", as `chooseDevice` does. This computer's
   * interfaces only.
   * @param {string} args
   * @returns {boolean}
   */
  openDevice(args) {
    return this.#send({ type: 'devices', args });
  }

  /**
   * Whether this interface wants audio: the engine sends audio frames only
   * then, on this connection and the next ones.
   * @param {boolean} on
   */
  setAudio(on) {
    if (on === this.#audio) return;
    this.#audio = on;
    this.#send({ type: 'audio', on });     // when not open, #hello sends it once greeted
  }

  /**
   * Whether this interface wants the fine spectrum of the VFO's channel: the
   * engine sends fine frames only then, on this connection and the next
   * ones, and only an engine whose hello lists "fine" among its `spectra` is
   * asked; an older one never is.
   * @param {boolean} on
   */
  setFine(on) {
    if (on === this.#fine) return;
    this.#fine = on;
    // When not open, #hello asks once greeted, if the engine knows the fine spectrum.
    if (this.#spectra.includes('fine')) this.#send({ type: 'fine', on });
  }

  /** Whether this interface asks the engine for the fine spectrum: it wants it, and the engine knows it. */
  get #asksFine() {
    return this.#fine && this.#spectra.includes('fine');
  }

  /** Disconnect and stop retrying; the engine idles once no client listens. */
  stop() {
    this.#running = false;
    clearTimeout(this.#timer);
    const socket = this.#socket;
    this.#socket = null;
    if (socket) socket.close(1000);
  }

  /**
   * Send a command, once the engine greeted this interface.
   * @param {Record<string, unknown>} command
   * @returns {boolean} false, sending nothing, when the stream is not open
   */
  #send(command) {
    const socket = this.#socket;
    if (!socket || !this.#greeted || socket.readyState !== WebSocket.OPEN) return false;
    socket.send(JSON.stringify(command));
    return true;
  }

  #connect() {
    let socket;
    try {
      socket = new WebSocket(this.#url);
    } catch (error) {
      // Some browsers throw at once when a policy blocks the address: retry later like any failure.
      console.error('Radiolack: cannot open the engine stream:', error);
      this.#retry();
      return;
    }
    socket.binaryType = 'arraybuffer';
    this.#socket = socket;
    this.#greeted = false;
    this.#awaitedId = 0;
    socket.addEventListener('message', (event) => this.#receive(socket, event));
    // A failed connection fires "error" then "close": the retry is scheduled on "close" only.
    socket.addEventListener('close', (event) => this.#closed(socket, event.code));
  }

  /**
   * @param {WebSocket} socket
   * @param {MessageEvent} event
   */
  #receive(socket, event) {
    if (socket !== this.#socket) return;
    if (typeof event.data === 'string') {
      this.#text(socket, event.data);
    } else if (this.#greeted && event.data instanceof ArrayBuffer && event.data.byteLength) {
      const kind = new Uint8Array(event.data, 0, 1)[0];
      if (kind === FRAME_KIND_SPECTRUM) {
        const frame = decodeFrame(event.data);
        if (frame) this.#handlers.onFrame(frame);
      } else if (kind === FRAME_KIND_AUDIO && this.#audio) {
        const frame = decodeAudio(event.data);
        if (frame) this.#handlers.onAudio(frame);
      } else if (kind === FRAME_KIND_FINE && this.#asksFine) {
        const frame = decodeFine(event.data);
        if (frame && this.#handlers.onFine) this.#handlers.onFine(frame);
      }       // a frame of another kind, such as a newer engine's, is ignored
    }
  }

  /**
   * A JSON message: the hello first, then states and errors.
   * @param {WebSocket} socket
   * @param {string} text
   */
  #text(socket, text) {
    let message;
    try {
      message = JSON.parse(text);
    } catch {
      return;
    }
    if (!message || typeof message !== 'object') return;
    if (!this.#greeted) {
      if (message.type === 'hello') this.#hello(socket, message);
    } else if (message.type === 'source') {
      const source = decodeSource(message);
      if (source) this.#handlers.onSource(source);
    } else if (message.type === 'demod') {
      const demod = decodeDemod(message);
      if (demod && demod.acknowledged >= this.#awaitedId) this.#handlers.onDemod(demod);
    } else if (message.type === 'bookmarks') {
      const decoded = decodeBookmarks(message);
      if (decoded) this.#handlers.onBookmarks(decoded.bookmarks, decoded.categories);
    } else if (message.type === 'band_plan') {
      const plan = decodeBandPlan(message);
      if (plan && this.#handlers.onBandPlan) this.#handlers.onBandPlan(plan);
    } else if (message.type === 'antenna_position') {
      const position = decodeAntennaPosition(message);
      if (position !== undefined && this.#handlers.onAntennaPosition) this.#handlers.onAntennaPosition(position);
    } else if (message.type === 'lora_keys') {
      const keys = decodeLoraKeys(message);
      if (keys && this.#handlers.onLoraKeys) this.#handlers.onLoraKeys(keys);
    } else if (message.type === 'entity_names') {
      const names = decodeEntityNames(message);
      if (names && this.#handlers.onEntityNames) this.#handlers.onEntityNames(names);
    } else if (message.type === 'follow') {
      const follow = decodeFollow(message);
      if (follow && this.#handlers.onFollow) this.#handlers.onFollow(follow);
    } else if (message.type === 'satellites') {
      const satellites = decodeSatellites(message);
      if (satellites && this.#handlers.onSatellites) this.#handlers.onSatellites(satellites);
    } else if (message.type === 'schedule') {
      const schedule = decodeSchedule(message);
      if (schedule && this.#handlers.onSchedule) this.#handlers.onSchedule(schedule);
    } else if (message.type === 'satellite_elements') {
      const outcome = decodeElementsImport(message);
      if (outcome && this.#handlers.onElementsImport) this.#handlers.onElementsImport(outcome);
    } else if (message.type === 'map_tiles') {
      const tiles = decodeMapTiles(message);
      if (tiles && this.#handlers.onMapTiles) this.#handlers.onMapTiles(tiles);
    } else if (message.type === 'scanner') {
      const scanner = decodeScanner(message);
      if (scanner) this.#handlers.onScanner(scanner);
    } else if (message.type === 'peaks') {
      const peaks = decodePeaks(message);
      if (peaks) this.#handlers.onPeaks(peaks);
    } else if (message.type === 'observations') {
      const observations = decodeObservations(message);
      if (observations) this.#handlers.onObservations(observations);
    } else if (message.type === 'scans') {
      const scans = decodeScans(message);
      if (scans && this.#handlers.onScans) this.#handlers.onScans(scans);
    } else if (message.type === 'scan') {
      const scan = decodeScan(message);
      if (scan && this.#handlers.onScan) this.#handlers.onScan(scan);
    } else if (message.type === 'preferences') {
      const values = decodePreferences(message);
      if (values) this.#handlers.onPreferences(values);
    } else if (message.type === 'recording') {
      const recording = decodeRecording(message);
      if (recording) this.#handlers.onRecording(recording);
    } else if (message.type === 'recordings') {
      const recordings = decodeRecordings(message);
      if (recordings) this.#handlers.onRecordings(recordings);
    } else if (message.type === 'storage') {
      const storage = decodeStorage(message);
      if (storage) this.#handlers.onStorage(storage);
    } else if (message.type === 'update') {
      const update = decodeUpdate(message);
      if (update) this.#handlers.onUpdate(update);
    } else if (message.type === 'remote') {
      const remote = decodeRemote(message);
      if (remote) this.#handlers.onRemote(remote);
    } else if (message.type === 'report') {
      const report = decodeReport(message);
      if (report) this.#handlers.onReport(report);
    } else if (message.type === 'drm_slide') {
      // A slideshow that shows nothing any more, or bytes that are no image: null.
      if (Number.isInteger(message.service) && this.#handlers.onDrmSlide) {
        this.#handlers.onDrmSlide(decodeDrmSlide(message), message.service);
      }
    } else if (message.type === 'drm_page') {
      const answer = decodeDrmPage(message);
      if (answer && this.#handlers.onDrmPage) this.#handlers.onDrmPage(answer);
    } else if (message.type === 'carrier') {
      const measure = decodeCarrier(message);
      if (measure) this.#handlers.onCarrier(measure);
    } else if (message.type === 'devices') {
      const devices = decodeDevices(message);
      if (devices && this.#handlers.onDevices) this.#handlers.onDevices(devices);
    } else if (message.type === 'rtl_devices') {
      const listed = decodeRtlDevices(message);
      if (listed && this.#handlers.onRtlDevices) this.#handlers.onRtlDevices(listed);
    } else if (message.type === 'radios') {
      const radios = decodeRadios(message);
      if (radios && radios.shown !== this.#shownRadio) {
        // The engine forgets what an interface followed on the radio it no longer shows.
        this.#shownRadio = radios.shown;
        this.#followResults(socket);
      }
      if (radios && this.#handlers.onRadios) this.#handlers.onRadios(radios);
    } else if (message.type === 'plugins') {
      const plugins = decodePluginsState(message);
      if (plugins && this.#handlers.onPlugins) this.#handlers.onPlugins(plugins);
    } else if (message.type === 'plugin_results') {
      const results = decodePluginResults(message);
      if (results && this.#handlers.onPluginResults) this.#handlers.onPluginResults(results);
    } else if (message.type === 'plugin_live') {
      const live = decodePluginLive(message);
      if (live && this.#handlers.onPluginLive) this.#handlers.onPluginLive(live);
    } else if (message.type === 'plugin_image') {
      const image = decodePluginImage(message);
      if (image && this.#handlers.onPluginImage) this.#handlers.onPluginImage(image);
    } else if (message.type === 'calibration') {
      const calibration = decodeCalibration(message);
      if (calibration && this.#handlers.onCalibration) this.#handlers.onCalibration(calibration);
    } else if (message.type === 'driver_pll') {
      const check = decodeDriverCheck(message);
      if (check) this.#handlers.onDriverCheck(check);
    } else if (message.type === 'error') {
      const command = COMMANDS.includes(message.command) ? message.command : null;
      this.#handlers.onError(String(message.message), command);
    }
  }

  /**
   * @param {WebSocket} socket
   * @param {any} message  a parsed hello
   */
  #hello(socket, message) {
    if (message.protocol !== PROTOCOL_VERSION) {
      // Reconnecting would meet the same engine: the page must be reloaded.
      this.#incompatible = true;
      socket.close(1000);
      return;
    }
    this.#greeted = true;
    this.#remote = message.remote === true;
    this.#version = typeof message.version === 'string' ? message.version : '';
    /** @param {unknown} list */
    const names = (list) => (Array.isArray(list) ? list.filter((name) => typeof name === 'string') : []);
    this.#scanners = names(message.scanners);
    this.#recordings = names(message.recording);
    this.#measures = names(message.measures);
    this.#listings = names(message.listings);
    this.#severalRadios = Array.isArray(message.radios);
    this.#spectra = names(message.spectra);
    this.#bandPlans = decodeBandPlans(message.band_plans);
    this.#plugins = decodePlugins(message.plugins);
    this.#transmit = message.transmit === true;
    this.#voice = decodeVoice(message.voice);
    this.#shownRadio = null;
    this.#remoteOff = false;
    this.#retryMs = RETRY_FIRST_MS;
    if (this.#audio) socket.send(JSON.stringify({ type: 'audio', on: true }));
    if (this.#asksFine) socket.send(JSON.stringify({ type: 'fine', on: true }));
    this.#followResults(socket);
    this.#handlers.onState('open');
  }

  /**
   * Follow every plugin's results on the radio shown, for an interface
   * that takes them: after the hello, and again once it shows another
   * radio. Nothing to an engine without plugins, which would refuse it.
   * @param {WebSocket} socket
   */
  #followResults(socket) {
    if (!this.#plugins.length || !this.#handlers.onPluginResults) return;
    socket.send(JSON.stringify({ type: 'plugin', results: this.#plugins.map((plugin) => plugin.id) }));
  }

  /**
   * @param {WebSocket} socket
   * @param {number} code  the close code
   */
  #closed(socket, code) {
    if (socket !== this.#socket) return;
    this.#socket = null;
    if (!this.#running) return;
    if (this.#incompatible) {
      this.#running = false;
      this.#handlers.onState('incompatible');
      return;
    }
    if (code === CLOSE_NOT_PAIRED) {
      // Reconnecting would meet the same refusal: the page must pair this device again.
      this.#running = false;
      this.#handlers.onState('unpaired');
      return;
    }
    if (code === CLOSE_REMOTE_OFF) this.#remoteOff = true;
    this.#retry();
  }

  #retry() {
    this.#handlers.onState(this.#remoteOff ? 'remote-off' : 'waiting');
    const delay = this.#retryMs;
    this.#retryMs = Math.min(RETRY_MAX_MS, delay * 2);
    this.#timer = window.setTimeout(() => { if (this.#running) this.#connect(); }, delay);
  }
}
