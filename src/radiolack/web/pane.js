/*
 * The plugins in the interface (docs/design/plugins.md, Interface): the
 * Decode menu's lines, which start, show and stop each plugin; the pane at
 * the right of the spectrum and waterfall, one tab per plugin that runs,
 * waits or stopped on the receiver shown, with its results as a table or a
 * journal and its own settings over them; the handle that folds it under
 * the speaker; and the chips under the frequency, the plugin that holds
 * the receiver with a lock whose card says what it holds, and after them
 * the suggestion's buttons, one per plugin that the band plan names within
 * reach (suggestions.js), whose press starts it or opens its card. A plugin whose
 * results go on a map, ADS-B's and APRS's, shows it above its table, or
 * its table or its journal, Stations | Journal, beside them both when the
 * pane takes the whole window (mapview.js), with each entity's track, kept
 * here for each plugin while its results come; a press on an entity, on
 * the map or in the table, selects it in both, and the table's centres the
 * map on it; when a finger's tap covers several, a list at the map's foot
 * asks which. On a phone, or
 * in a narrow window, one view shows at a time: the handle opens the
 * results over the whole window, Spectrum, with its back chevron, goes
 * back, the settings and the lock's card rise from the bottom edge, and
 * Map | Aircraft, or
 * Map | Stations | Journal, shows one of them, the selected entity's
 * details at the map's foot. The views' names come from the plugin. The
 * satellites' tab has views of its own (satelliteviews.js): Sky | Map
 * above the timeline and the table, the sky plot and the map side by side
 * in the whole window, and Passes | Map on one view, Passes holding the
 * sky plot, the timeline and the table; a press on a pass, a satellite's
 * dot, its row or its place on the map selects it, the one followed or
 * the table's first by default. Once a satellite is received
 * automatically (schedule.js), its Auto box ticked on its row, the
 * timeline draws each pass by the schedule, a press on one opening its
 * card, a sheet on one view, with Skip or Schedule, and the tab says the
 * minute's notice of a pass that takes the receiver shown, with Skip, and
 * the pass that holds it, with Show. Beside the plugins' tabs, a DRM station
 * that sends Journaline has a "DRM" tab of its pages, which appears as they
 * come without opening the pane, the owner's choice of 2026-12-11
 * (journaline.js). A plugin that gives images, SSTV, shows them as
 * imagesview.js draws them: the image being received, which comes row by
 * row, kept here for each plugin, and the images' PNG files, asked for
 * while its tab shows, newest first, a few at a time, and held as object
 * URLs until they leave its results; Meteor-M's passes too (meteortab.js),
 * the other views of the pass shown asked for as it shows in one, and let
 * go once another pass shows.
 * plugins.js says what they show; this module draws them and sends the
 * plugin messages.
 */

import {
  cardDetails, cellText, chips, columnName, droppedLine, elsewhereTabs, entityDetails, entityName, holdsText, inputText,
  isActive, isFrequency, isLongText, journalLine, journalStopText, keepResults, mapAircraft, namedEntities, outputPort,
  outputText, refusedText, resultsCount, saveButton, seenAt, seenText, showsMap, tableColumns, tableSections, NAME_MAX,
  settingText, settingValue, sortEntities, startChoices, stateText, takenInput, nextTab, runningTabs, tabKey, tabOrder,
  possessive, decodedText, decodeOrder, iqButton, iqStopText, recordingRow, recordingsHeld, resultsClock,
  GROUP_FIELD, OUTPUT_HOST, PRIVATE_LAW, TRANSMIT_NOTE, WHY_CARD,
} from './plugins.js';
import { formatFrequency } from './frequency.js';
import { backButton, closeButton, decoderIcon, sortArrow } from './icons.js';
import {
  DESCRIBED_KEY, LIMIT as DESCRIBED_LIMIT, blankField, changedText, described, formOf, nextBit, readDescriptions,
  sameDescription, summary, tickedText, tooLong,
} from './described.js';
import { drawForm, readForm } from './describedform.js';
import { keepTracks } from './map.js';
import { cardChoices, followedEntries, suggestions } from './suggestions.js';
import { MapView } from './mapview.js';
import { mapBackgroundOf } from './stream.js';
import { DIMMING, trackSeconds } from './mapsettings.js';
import { DEFAULT_UNITS } from './units.js';
import { MESH_VIEW, NO_FOLLOW, NO_SCHEDULE, OVERLAY_VIEW } from './stream.js';
import {
  autoCommand, autoOf, bannerText, noticeText, noticedPass, passCard, passCommand, passKind, scheduledPass,
  unfollowedText, upText,
} from './schedule.js';
import { SATELLITES_ID, headText, noticeOf, satelliteRows } from './satellitetab.js';
import { FAX_ID, STATION_KEY, khz, stationGroups, stationLine } from './faxtab.js';
import { FT8_ID, headWhere, legendItems, slotsLine } from './ft8tab.js';
import {
  LORA_ID, channelsLine, formatLegend, lineHead, loraCell, loraColumns, loraDetails, loraRow,
} from './loratab.js';
import { KeysPart } from './lorakeys.js';
import {
  NAVTEX_ID, STATION_KEYS, frequenciesLine, lostParts, nameLabel, navtexCell, navtexColumns, navtexDetails, navtexHead,
  navtexRow, navtexSeen, navtexStations, stationKey, stationName,
} from './navtextab.js';
import {
  ACARS_ID, acarsChannelsLine, acarsColumns, acarsDetails, acarsFlight, acarsLine, acarsRow, latestSent, missingParts,
} from './acarstab.js';
import { SatelliteSettings } from './satelliteform.js';
import { PassTimeline, SkyPlot, groundTrack, passId, seenCircle, selectedSatellite, skyScene, timelineRows }
  from './satelliteviews.js';
import { hasPages, hasSlides } from './drmstate.js';
import { DRM_TAB, back, columnCount, follow as followLink, serviceName } from './journaline.js';
import { MIME, drmViews, slideName } from './slideshow.js';
import { FIRST_VIEW, ImageFiles, THUMBNAIL_VIEW, byHttp, wantedFiles } from './imagefiles.js';
import { ASK_AGAIN_MS, ImagesView, keepChosen, receive, shownImage, toAsk } from './imagesview.js';
import { LINES_SETTING, PASSES_PLUGINS, activity, passView, shownPass } from './meteortab.js';

/** @typedef {import('./mapview.js').MapBackground} MapBackground */
/** @typedef {import('./stream.js').MapTiles} MapTiles */
/** @typedef {import('./stream.js').EngineStream} Stream */
/** @typedef {import('./stream.js').PluginEntry} PluginEntry */
/** @typedef {import('./stream.js').PluginState} PluginState */
/** @typedef {import('./stream.js').PluginsState} PluginsState */
/** @typedef {import('./stream.js').PluginResults} PluginResults */
/** @typedef {import('./stream.js').RadiosState} RadiosState */
/** @typedef {import('./stream.js').Radio} Radio */
/** @typedef {import('./stream.js').RecordingList} RecordingList */
/** @typedef {import('./stream.js').DecodedRecording} DecodedRecording */
/** @typedef {import('./plugins.js').KeptResults} KeptResults */
/** @typedef {import('./stream.js').AntennaPosition} AntennaPosition */
/** @typedef {import('./units.js').Units} Units */
/** @typedef {import('./mapsettings.js').MapSettings} MapSettings */
/** @typedef {import('./suggestions.js').Decoded} Decoded */
/** @typedef {import('./suggestions.js').Reach} Reach */
/** @typedef {import('./suggestions.js').Suggestion} Suggestion */
/** @typedef {import('./map.js').Track} Track */
/** @typedef {import('./stream.js').FollowState} FollowState */
/** @typedef {import('./stream.js').SatellitesState} SatellitesState */
/** @typedef {import('./stream.js').ElementsImport} ElementsImport */
/** @typedef {import('./satellitetab.js').SatelliteRow} SatelliteRow */
/** @typedef {import('./drmstate.js').DrmState} DrmState */
/** @typedef {import('./journaline.js').DrmPage} DrmPage */
/** @typedef {import('./journaline.js').DrmPageAnswer} DrmPageAnswer */
/** @typedef {import('./slideshow.js').DrmSlide} DrmSlide */
/** @typedef {import('./stream.js').PluginLive} PluginLive */
/** @typedef {import('./stream.js').PluginImageFile} PluginImageFile */
/** @typedef {import('./imagesview.js').LiveImage} LiveImage */
/** @typedef {'map' | 'table' | 'journal'} View */
/**
 * A tab as drawn: the receiver shown's plugin's, tagged while it decodes a recording, or another receiver's.
 * @typedef {{key: string, tab: {id: string, name: string, count: number, shown: boolean, recording: boolean} | null,
 *   other: import('./plugins.js').ElsewhereTab | null}} PaneTab
 */

/**
 * What the pane needs from the rest of the interface.
 * @typedef {object} PaneHost
 * @property {Stream} stream
 * @property {() => boolean} sourceTunes      the receiver shown tunes, its own settings allowing
 * @property {() => {centreHz: number, rateHz: number} | null} capture  the receiver shown's
 * @property {(radio: Radio) => string} radioLabel  "Receiver 2 · RTL-SDR"
 * @property {(menu: string | null) => void} openMenu  opens a menu by name, or closes the menu
 * @property {() => void} onLayout             the spectrum's width changed
 * @property {MapSettings} mapSettings        the card that the map's Map settings opens, and the maps' preferences
 * @property {() => Map<number, number>} downlinkPicks  the downlinks chosen for Follow, by satellite (satellitetab.js)
 * @property {(number: number, hz: number | null) => void} pickDownlink  keeps a satellite's choice; null: its default
 */

const PANE_MIN_PX = 320;          // the pane's narrowest, and the spectrum's
const SATELLITES_WIDE_PX = 520;   // the satellites' table shows the look and the downlink from this width
const PRESS_HOLD_MS = 3000;       // the longest that a press keeps what it lands on, should its end never come
const JOURNAL_LINES = 200;        // the latest messages that a journal shows, of the 1,000 that the results keep
// Where the results and the spectrum show one at a time: a window narrower than 720 px, or a phone on its side.
const ONE_VIEW = window.matchMedia('(max-width: 719.98px), (pointer: coarse) and (max-height: 500px)');
const COARSE = window.matchMedia('(pointer: coarse)');
const SVG_NS = 'http://www.w3.org/2000/svg';
const ICONS = {
  settings: 'M4 7h9M17 7h3M4 17h3M11 17h9',
  maximize: 'M4.5 9V4.5H9M15 4.5h4.5V9M19.5 15v4.5H15M9 19.5H4.5V15',
  restore: 'M9 4.5V9H4.5M15 4.5V9h4.5M19.5 15H15v4.5M4.5 15H9v4.5',
  fold: 'M9.5 6l6 6-6 6',
  plus: 'M12 5v14M5 12h14',
  decode: 'M3 8.5c1.5-3.6 3-3.6 4.5 0s3 3.6 4.5 0 3-3.6 4.5 0 3 3.6 4.5 0',
  lock: 'M8.5 10.5V7.8a3.5 3.5 0 0 1 7 0v2.7',
};

/**
 * An element with its class and text.
 * @template {keyof HTMLElementTagNameMap} K
 * @param {K} tag
 * @param {string} [className]
 * @param {string} [text]
 * @returns {HTMLElementTagNameMap[K]}
 */
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

/**
 * An icon of the interface's set, its path drawn in the text's colour.
 * @param {keyof typeof ICONS} name
 * @returns {SVGSVGElement}
 */
function paneIcon(name) {
  const svg = document.createElementNS(SVG_NS, 'svg');
  svg.setAttribute('class', 'ico');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  const path = document.createElementNS(SVG_NS, 'path');
  path.setAttribute('d', ICONS[name]);
  svg.append(path);
  if (name === 'settings') {
    for (const [cx, cy] of [[15, 7], [9, 17]]) {
      const circle = document.createElementNS(SVG_NS, 'circle');
      circle.setAttribute('cx', String(cx));
      circle.setAttribute('cy', String(cy));
      circle.setAttribute('r', '2');
      svg.append(circle);
    }
  } else if (name === 'decode') {
    for (const x of [4, 10, 16]) {
      const rect = document.createElementNS(SVG_NS, 'rect');
      for (const [key, value] of [['x', x], ['y', 14.5], ['width', 4], ['height', 4], ['rx', 0.8]]) {
        rect.setAttribute(String(key), String(value));
      }
      if (x === 10) rect.setAttribute('class', 'fill');
      svg.append(rect);
    }
  } else if (name === 'lock') {
    const rect = document.createElementNS(SVG_NS, 'rect');
    for (const [key, value] of [['x', 5.5], ['y', 10.5], ['width', 13], ['height', 9.5], ['rx', 1.6]]) {
      rect.setAttribute(String(key), String(value));
    }
    svg.append(rect);
  }
  return svg;
}

/**
 * A button with an icon alone, named for assistive technologies.
 * @param {keyof typeof ICONS} icon
 * @param {string} label
 * @param {string} [className]
 * @returns {HTMLButtonElement}
 */
function iconButton(icon, label, className = 'pane-icon') {
  const button = el('button', className);
  button.type = 'button';
  button.setAttribute('aria-label', label);
  button.title = label;
  button.append(paneIcon(icon));
  return button;
}

/**
 * A view's name, from the plugin: its table is named after its entities.
 * @param {PluginEntry} entry
 * @param {View} view
 */
function viewName(entry, view) {
  if (view === 'map') return 'Map';
  if (view === 'journal') return entry.journalName;
  const name = entry.entityNames.several;
  return name.charAt(0).toUpperCase() + name.slice(1);
}

/**
 * Whether a press on a row opens its entity's card: a plugin whose
 * entities take names, or LoRa's, whose table leaves fields out.
 * @param {PluginEntry} entry
 */
const hasCards = (entry) => entry.names || entry.id === LORA_ID;

/**
 * The switch among a plugin's views, which shows one at a time: Map |
 * Aircraft on one view, Stations | Journal under a map, and the pagers'
 * Messages | Addresses without one.
 * @param {PluginEntry} entry
 * @param {View[]} views
 * @returns {HTMLElement}
 */
function viewSwitch(entry, views) {
  const group = el('div', 'segmented map-switch');
  group.setAttribute('role', 'group');
  group.setAttribute('aria-label', 'Show');
  for (const view of views) {
    const b = el('button', '', viewName(entry, view));
    b.type = 'button';
    b.dataset.shows = view;
    b.setAttribute('aria-pressed', 'false');
    group.append(b);
  }
  return group;
}

/** The pagers' plugin (plugins.md, Where Pagers stands), whose line under the head counts FLEX's messages dropped. */
const PAGERS_ID = 'pagers';

export class PluginsPane {
  /** @type {PaneHost} */
  #host;
  /** @type {PluginEntry[]} */
  #entries = [];
  /** @type {PluginsState | null} */
  #state = null;
  /** @type {RadiosState | null} */
  #radios = null;
  /** @type {Map<string, KeptResults>} */
  #results = new Map();
  /** @type {string | null} */
  #tab = null;              // the tab shown
  /** @type {HTMLElement | null} */
  #whyOpener = null;        // the button whose Why?'s card is open: the settings' Why? or a journal's Reply
  /** @type {string[]} */
  #order = [];              // the tabs' keys, in the order they keep (tabOrder)
  /** @type {string | null} */
  #choosing = null;         // the plugin whose switch asks where it starts
  /** @type {string | null} */
  #listing = null;          // the plugin whose start lists the recordings it may decode
  /** @type {RecordingList | null} */
  #recordings = null;       // the recordings folder's, which this computer's interface asks for as Decode shows
  /** @type {string | null} */
  #pending = null;          // a plugin started or shown from here, whose tab opens once it runs
  #pressTimer = 0;          // while a press on what the pane draws again lasts, until its click: its draws wait
  /** @type {{tab: string | null, radio: number | null}} */
  #pressOn = { tab: null, radio: null };    // the tab and receiver shown as it began
  #folded = ONE_VIEW.matches;   // on one view, the results come only when this interface asks for them
  #full = false;
  #widthPx = 0;             // 0: the default share of the window
  #settingsOpen = false;
  /** @type {boolean} */
  #reopening = false;       // the connection is back, its plugins' state not yet received
  #settingsSkipped = false; // the settings' draw waits for the text field typed in to lose the focus
  /** @type {string | null} */
  #focusChoices = null;     // the plugin whose switch opened its choices, the first of which takes the focus
  /** @type {{column: string | null, ascending: boolean}} */
  #sort = { column: null, ascending: true };
  #keys = { decode: '', layout: '', tabs: '', head: '', body: '', chips: '', handle: '', settings: '', foot: '' };
  /** @type {{x0: number, w0: number} | null} */
  #drag = null;
  /** @type {MapView | null} */
  #map = null;              // made with the first tab that has a map, then kept with its view
  #resultsArea = el('div', 'results-area');     // the table beside the map
  /** @type {string | null} */
  #selected = null;         // the entity selected on the map and in the table
  #mapShown = false;        // the tab shown draws its map: the ISM sensors' once a sensor gives its position
  /** @type {Record<string, string>} */
  #entityNames = {};        // the names that the user gave the plugins' entities, by plugin and key (nameKey)
  /** @type {string | null} */
  #carded = null;           // the entity whose card is open, for a plugin whose entities have one (hasCards)
  /**
   * The described protocol whose card is open: its plugin, the name it had
   * (null for a new one), its box, the form's timings typed for every
   * slicer, the setting's text when Save or Remove sent it (null before),
   * the name that Save sent, and Remove's first press.
   * @type {{id: string, editing: string | null, on: boolean, timings: Record<string, string>,
   *   sentFrom: string | null, saved: string | null, removing: boolean} | null}
   */
  #describing = null;
  /** @type {string[]} */
  #choices = [];            // the entities under a finger, among which the map's foot asks which
  /** @type {Map<string, View>} */
  #shows = new Map();       // each plugin's view chosen to show alone, its first until one is: on one view, any;
                            // under a map, its table or its journal
  /** @type {{key: string, element: HTMLElement} | null} */
  #switch = null;           // the views' switch, made again for another plugin's views
  /** @type {Map<string, HTMLButtonElement>} */
  #saves = new Map();       // the Save buttons of the tab shown, in its head, by their act: journal, channel-iq
  /** @type {{read: HTMLElement, bar: HTMLElement} | null} */
  #reading = null;          // how far the tab shown's recording was read, in its head
  /** @type {Map<string, Map<string, Track>>} */
  #tracks = new Map();      // each plugin's entities' tracks, by its id
  /** @type {AntennaPosition | null} */
  #antenna = null;
  /** @type {MapTiles | null} */
  #tiles = null;            // each plugin's map's background
  /** @type {Units} */
  #units = DEFAULT_UNITS;   // this interface's, for the results and the maps
  /** @type {Decoded[]} */
  #decoded = [];            // the band plan's entries that name a plugin
  /** @type {Reach | null} */
  #reach = null;            // where the receiver shown listens
  #suggesting = true;       // this interface's Suggestions switch
  /** @type {Suggestion[]} */
  #suggested = [];          // the buttons drawn
  /** @type {SatellitesState | null} */
  #satellites = null;       // the satellites message's
  /** @type {FollowState} */
  #follow = NO_FOLLOW;      // the radio shown's Follow
  #followNote = '';         // why the engine refused a Follow, above the satellites' table
  #followNoteTimer = 0;
  /** @type {import('./stream.js').ScheduleState} */
  #schedule = NO_SCHEDULE;  // the schedule message's
  /** @type {{key: string, pass: import('./satelliteviews.js').SatellitePass} | null} */
  #passOpen = null;         // the pass whose card is open
  /** @type {KeysPart} */
  #loraKeys;
  /** @type {SatelliteSettings} */
  #satSettings;
  /** @type {string | null} */
  #satChosen = null;        // the satellite that the user selected, if any
  /** @type {'sky' | 'map'} */
  #satTop = 'sky';          // what the pane beside the spectrum shows above the timeline
  /** @type {'passes' | 'map'} */
  #satShows = 'passes';     // what one view shows
  #satFootClosed = false;   // the selected satellite's details closed at the map's foot, until another is selected
  /** @type {SkyPlot | null} */
  #sky = null;
  /** @type {PassTimeline | null} */
  #timeline = null;
  #satArea = el('div', 'results-area sat-area');      // the notice and the table
  #satShape = '';           // what the notice and the table hold but their figures, which change in place
  #satRow = el('div', 'sat-top');                     // the sky plot and the map side by side
  /** @type {DrmState | null} */
  #drm = null;              // the VFO's DRM state, in DRM
  /** @type {number | null} */
  #drmService = null;       // the Journaline service shown, by its short id
  /** @type {number[]} */
  #drmPath = [];            // the pages opened from its point of entry, the one shown last
  /** @type {Map<string, DrmPage | null>} */
  #drmPages = new Map();    // the pages that the engine sent, by service and object
  #drmAsked = '';           // the page asked for last, with the revision of the pages then
  /** @type {'pages' | 'slideshow'} */
  #drmView = 'pages';       // what the DRM tab shows, when the station sends both
  /** @type {{service: number, id: number, url: string, name: string} | null} */
  #drmSlide = null;         // the slideshow's image held, as an object URL, until another comes or the station goes
  #drmSlideAsked = '';      // the image asked for last, by service and id
  /** @type {{key: string, element: HTMLElement} | null} */
  #satSwitch = null;
  /** @type {ImagesView | null} */
  #imagesView = null;       // made with the first tab of a plugin that gives images, then kept
  /** @type {Map<string, {fields: Record<string, unknown>, image: LiveImage | null}>} */
  #live = new Map();        // what each plugin that gives images shows, the image being received among it
  /** @type {Map<string, Map<number, string>>} */
  #pngs = new Map();        // each plugin's images' PNG files held, as object URLs, by number
  /** @type {Map<string, Map<number, string>>} */
  #thumbnails = new Map();  // their thumbnails, likewise
  /** @type {ImageFiles} */
  #files = new ImageFiles((file, png) => {      // the files on their way by HTTP
    if (file.radio !== this.#shownRadio()) return;
    this.#holdImage(file.plugin, file.number, file.view === FIRST_VIEW ? '' : file.view, png);
    if (file.plugin === this.#tab) this.#drawBody();
  });
  /** @type {Map<string, Map<number, import('./stream.js').ImageMesh>>} */
  #meshes = new Map();      // each plugin's images' meshes, by number
  /** @type {'image' | 'map'} */
  #passShows = 'image';     // Image | Map in Meteor-M's tab, while the map is not beside the image
  /** @type {Map<string, Map<number, number>>} */
  #asked = new Map();       // the PNG files asked for through the stream, by plugin and number, with when
  /** @type {Map<string, number | null>} */
  #chosen = new Map();      // the image chosen in each plugin's gallery, by number
  /** @type {Map<string, string | null>} */
  #viewChosen = new Map();  // the view chosen for each plugin's pass shown, null for its first
  /** @type {Map<string, Map<string, string>>} */
  #viewPngs = new Map();    // the other views' PNG files of each plugin's pass shown, by "number:view"
  /** @type {Map<string, {key: string, at: number}>} */
  #viewAsked = new Map();   // the view, or the mesh, asked for last through the stream, by plugin, with when
  /** @type {Map<string, boolean>} */
  #borders = new Map();     // Borders pressed in each plugin's tab, else as its setting Coastlines and borders says
  /** @type {'gallery' | 'journal'} */
  #imagesFoot = 'gallery';  // what the foot of a plugin's images shows
  /** @type {{key: string, element: HTMLElement}} */
  #imagesJournal = { key: '', element: el('ol') };

  #list = /** @type {HTMLElement} */ (document.getElementById('decode-list'));
  #decodeTabs = /** @type {HTMLButtonElement[]} */ ([...document.querySelectorAll('#decode-tabs button')]);
  #note = /** @type {HTMLElement} */ (document.getElementById('decode-note'));
  #pane = /** @type {HTMLElement} */ (document.getElementById('pane'));
  #divider = /** @type {HTMLElement} */ (document.getElementById('pane-divider'));
  #tabs = /** @type {HTMLElement} */ (document.getElementById('pane-tabs'));
  #head = /** @type {HTMLElement} */ (document.getElementById('pane-head'));
  #slots = /** @type {HTMLElement} */ (document.getElementById('pane-slots'));  // FT8 and WSPR's line under the head, or LoRa's
  #slotsKey = '';           // what the slots' line holds but its figures, which change in place
  #body = /** @type {HTMLElement} */ (document.getElementById('pane-body'));
  #panel = /** @type {HTMLElement} */ (document.getElementById('pane-settings'));
  #handle = /** @type {HTMLButtonElement} */ (document.getElementById('pane-handle'));
  #chips = /** @type {HTMLElement} */ (document.getElementById('plugin-chips'));
  #card = /** @type {HTMLElement} */ (document.getElementById('plugin-card'));
  #paneScrim = /** @type {HTMLElement} */ (document.getElementById('pane-scrim'));
  #cardScrim = /** @type {HTMLElement} */ (document.getElementById('plugin-scrim'));

  /** @param {PaneHost} host */
  constructor(host) {
    this.#host = host;
    this.#satSettings = new SatelliteSettings(host.stream);
    this.#loraKeys = new KeysPart((change) => host.stream.changeLoraKeys(change));
    this.#list.addEventListener('click', (event) => this.#onDecodeClick(event));
    for (const tab of this.#decodeTabs) {
      tab.addEventListener('click', () => this.#showDecodeTab(tab.dataset.decodeTab ?? ''));
    }
    // A button drawn again under a press loses it: the browser then sends no click. Whatever the pane draws again
    // as results and states come, its map aside, waits for the press's click, which the window sees first, its
    // cancel, the turn after its release, which brings its click first, or PRESS_HOLD_MS.
    for (const part of [this.#list, this.#tabs, this.#head, this.#panel, this.#handle, this.#chips, this.#card]) {
      part.addEventListener('pointerdown', () => this.#startPress());
    }
    this.#body.addEventListener('pointerdown', (event) => {
      if (/** @type {Element} */ (event.target).closest('table.results, ol.journal, button, a, input, select')) {
        this.#startPress();
      }
    });
    window.addEventListener('click', (event) => {
      // Another receiver, or in the pane another tab, took the place of the one shown as the press began, whose
      // controls it held: it would act on what it did not show.
      const target = /** @type {Node} */ (event.target);
      const tabParts = [this.#head, this.#body, this.#panel];
      const gone = this.#pressOn.radio !== this.#shownRadio() ? [...tabParts, this.#list, this.#tabs, this.#chips]
        : this.#pressOn.tab !== this.#tab ? tabParts : [];
      if (this.#pressTimer && gone.some((part) => part.contains(target))) {
        event.preventDefault();
        event.stopPropagation();
      }
      this.#endPress();
    }, true);
    window.addEventListener('pointercancel', () => this.#endPress(), true);
    window.addEventListener('pointerup', () => {
      const press = this.#pressTimer;     // this press, not one that would begin meanwhile
      if (press) window.setTimeout(() => { if (this.#pressTimer === press) this.#endPress(); }, 0);
    }, true);
    this.#tabs.addEventListener('click', (event) => this.#onTabsClick(event));
    this.#tabs.addEventListener('keydown', (event) => this.#onTabsKey(event));
    this.#head.addEventListener('click', (event) => this.#onHeadClick(event));
    this.#body.addEventListener('click', (event) => this.#onBodyClick(event));
    this.#body.addEventListener('change', (event) => this.#onBodyChange(event));
    this.#panel.addEventListener('change', (event) => this.#onSettingChange(event));
    this.#panel.addEventListener('click', (event) => {
      const target = /** @type {Element} */ (event.target);
      // A transmit function's switch stays off: greyed, yet focusable so that a screen reader reads it.
      if (target instanceof HTMLInputElement && target.dataset.transmit) { event.preventDefault(); return; }
      const why = /** @type {HTMLElement | null} */ (target.closest('[data-why]'));
      const describe = /** @type {HTMLElement | null} */ (target.closest('[data-describe]'));
      if (why) this.#toggleWhy(why);
      else if (describe) this.#openDescribed(describe);
      else if (target.closest('[data-close]')) this.#closeSettings();
    });
    // A draw skipped while a text field was typed in comes once the focus has left it, a turn later, when the
    // control that takes the focus next has it, so that the draw gives it back to that control.
    this.#panel.addEventListener('focusout', () => {
      if (!this.#settingsSkipped) return;
      window.setTimeout(() => { if (this.#settingsSkipped) this.#drawSettings(); }, 0);
    });
    this.#handle.addEventListener('click', () => {
      this.#fold(false);
      /** @type {HTMLElement | null} */ (this.#tabs.querySelector('[aria-selected="true"]'))?.focus();
    });
    this.#chips.addEventListener('click', (event) => this.#onChipClick(event));
    this.#card.addEventListener('click', (event) => this.#onCardClick(event));
    this.#card.addEventListener('change', (event) => {
      // The described protocol's coding and check show the fields they take.
      const key = /** @type {HTMLElement} */ (event.target).dataset.d;
      if (this.#describing && (key === 'slicer' || key === 'check')) this.#redrawDescribed(null, key);
    });
    this.#card.addEventListener('keydown', (event) => {
      const target = event.target;
      if (event.key === 'Enter' && target instanceof HTMLInputElement && target.dataset.entityName !== undefined) {
        event.preventDefault();
        this.#saveEntityName();
      }
    });
    // Escape closes the card or the settings only from the pane, the card, the chips or the page itself: the
    // menus, the dialogs and the other cards keep theirs, and so does Map settings' card in the map, which stops
    // its keys before they reach the document.
    document.addEventListener('keydown', (event) => {
      if (event.key !== 'Escape') return;
      const target = event.target;
      if (target instanceof Element && target !== document.body
        && !target.closest('#pane, #plugin-card, #plugin-chips')) return;
      if (!this.#card.hidden) {
        this.#closeCardToOpener();
        event.stopPropagation();
      } else if (this.#settingsOpen) { this.#closeSettings(); event.stopPropagation(); }
    });
    document.addEventListener('pointerdown', (event) => {
      const target = /** @type {Element} */ (event.target);
      // A described protocol's card closes by its Cancel or Escape alone: a press elsewhere keeps what was typed.
      if (!this.#card.hidden && this.#card.dataset.kind !== 'describe'
        && !target.closest('#plugin-card, #plugin-chips, #plugin-scrim, [data-why]')) {
        this.#closeCard();
      }
    });
    this.#divider.setAttribute('aria-valuemin', String(PANE_MIN_PX));
    this.#divider.addEventListener('pointerdown', (event) => this.#dragStart(event));
    this.#divider.addEventListener('pointermove', (event) => this.#dragMove(event));
    for (const type of ['pointerup', 'pointercancel', 'lostpointercapture']) {
      this.#divider.addEventListener(type, () => { this.#drag = null; });
    }
    this.#divider.addEventListener('keydown', (event) => {
      const step = event.key === 'ArrowLeft' ? 40 : event.key === 'ArrowRight' ? -40 : 0;
      if (!step) return;
      event.preventDefault();
      this.#setWidth(this.#currentWidth() + step);
    });
    // A sheet's scrim takes the press that closes it, which would otherwise reach what lies under it. It closes
    // the sheet on the click, not on the press: on a touch screen the click follows the finger's lift wherever it
    // lands, and a scrim gone at the press would hand it to a button under it.
    for (const scrim of [this.#paneScrim, this.#cardScrim]) {
      scrim.addEventListener('pointerdown', (event) => event.preventDefault());
    }
    this.#paneScrim.addEventListener('click', () => this.#closeSettings());
    this.#cardScrim.addEventListener('click', () => this.#closeCardToOpener());
    window.addEventListener('resize', () => { this.#applyLayout(); this.#drawTabs(); });
    // The card placed under its chip, or risen from the bottom edge, is placed again at its next opening.
    ONE_VIEW.addEventListener('change', () => {
      this.#closeCard();
      this.#keys.settings = '';
      this.#drawSettings();
      this.#drawBody();       // Map | Aircraft comes or goes
    });
    // "Seen" moves on, and the head follows the receiver's capture, which the source state brings.
    window.setInterval(() => { if (this.#shown()) { this.#drawHead(); this.#drawBody(); } }, 1000);
  }

  /** A new connection: the hello's plugins, nothing kept from before. */
  reset() {
    this.#entries = this.#host.stream.plugins;
    this.#state = null;
    this.#reopening = true;
    this.#keys.settings = '';
    this.#follow = NO_FOLLOW;
    this.#results.clear();
    this.#tracks.clear();
    this.#dropImages();
    this.#order = [];
    this.#choosing = null;
    this.#listing = null;
    this.#recordings = null;
    this.#pending = null;
    this.#note.hidden = true;
    this.#redraw();
  }

  /**
   * The recordings folder's recordings, among which a decoder's start
   * offers those that it may decode, on this computer's interface.
   * @param {RecordingList} list
   */
  setRecordings(list) {
    this.#recordings = list;
    this.#drawDecode();
  }

  /** @param {RadiosState} radios */
  setRadios(radios) {
    if (this.#radios && radios.shown !== this.#radios.shown) {
      this.#results.clear();      // another receiver's: its results come again
      this.#tracks.clear();
      this.#dropImages();
      this.#closeCard();
      // Its plugins' state comes after this message, once its process can send it: until then, nothing runs
      // on it that the pane would show, rather than the former receiver's plugins as its own.
      this.#state = null;
      this.#reopening = false;      // nor the former receiver's settings
    }
    this.#radios = radios;
    this.#satSettings.auto.setRadios(radios.radios, this.#host.radioLabel);
    this.#keepOrder();
    this.#redraw();
  }

  /** @param {PluginsState} state */
  setState(state) {
    this.#state = state;
    this.#reopening = false;
    const active = this.#tabIds();
    // A plugin started here, or one that the user asked to see, opens its tab once it runs.
    if (this.#pending !== null && active.includes(this.#pending)) {
      this.#tab = this.#pending;
      this.#pending = null;
      this.#folded = false;
    } else if (!active.length) {
      // The first plugin to start brings the pane beside the spectrum; on one view, the handle alone, which
      // counts its results, as another interface's start would otherwise take this one's screen.
      this.#folded = ONE_VIEW.matches;
    }
    if (this.#tab === null || !active.includes(this.#tab)) this.#tab = active[0] ?? null;
    if (this.#tab === null) this.#settingsOpen = false;
    this.#keepOrder();
    this.#redraw();
    this.#describedSaved();
  }

  /** @param {PluginResults} results */
  setResults(results) {
    const kept = keepResults(this.#results, results);
    const entry = this.#entry(results.id);
    if (entry?.views.includes('images')) this.#keepImages(entry.id, kept.images);
    // The tracks grow while the results come, whichever tab shows.
    if (entry?.views.includes('map')) {
      keepTracks(this.#tracksOf(entry.id), mapAircraft(results.entities), this.#clock(entry.id), entry.trackS);
    }
    this.#drawTabs();
    this.#drawHandle();
    if (results.id === this.#tab) this.#drawBody();
  }

  /**
   * What a plugin that gives images shows: the image being received takes
   * the rows that came.
   * @param {PluginLive} live
   */
  setLive(live) {
    const held = this.#live.get(live.id)?.image ?? null;
    this.#live.set(live.id, { fields: live.fields, image: receive(held, live.image) });
    if (live.id === this.#tab) this.#drawBody();
  }

  /**
   * One of a plugin's images, which this interface asked for through the
   * stream, or its mesh alone, held while the plugin keeps it.
   * @param {PluginImageFile} file
   */
  setImage(file) {
    const key = `${file.number}:${file.view}`;
    if (this.#viewAsked.get(file.id)?.key === key) this.#viewAsked.delete(file.id);
    if (!file.view) this.#asked.get(file.id)?.delete(file.number);
    if (file.mesh && this.#results.get(file.id)?.images?.some((image) => image.number === file.number)) {
      let meshes = this.#meshes.get(file.id);
      if (!meshes) this.#meshes.set(file.id, meshes = new Map());
      meshes.set(file.number, file.mesh);
    }
    if (file.png) this.#holdImage(file.id, file.number, file.view ?? '', new Blob([file.png], { type: 'image/png' }));
    if (file.id === this.#tab) this.#drawBody();
  }

  /**
   * An image's file held as an object URL while the plugin keeps the image.
   * @param {string} id
   * @param {number} number
   * @param {string} view  its thumbnail, another view of a pass, held while that pass shows, or empty for its first
   * @param {Blob} png
   */
  #holdImage(id, number, view, png) {
    if (!this.#results.get(id)?.images?.some((image) => image.number === number)) return;
    /** @param {Map<string, Map<any, string>>} files @param {string | number} key */
    const hold = (files, key) => {
      let urls = files.get(id);
      if (!urls) files.set(id, urls = new Map());
      const before = urls.get(key);
      if (before) URL.revokeObjectURL(before);
      urls.set(key, URL.createObjectURL(png));
    };
    if (view === THUMBNAIL_VIEW) hold(this.#thumbnails, number);
    else if (view) hold(this.#viewPngs, `${number}:${view}`);
    else hold(this.#pngs, number);
  }

  /**
   * A plugin's images as its results list them: the PNG files of those that
   * left let go.
   * @param {string} id
   * @param {import('./stream.js').PluginImage[]} images
   */
  #keepImages(id, images) {
    const kept = new Set(images.map((image) => image.number));
    for (const urls of [this.#pngs.get(id), this.#thumbnails.get(id)]) {
      for (const [number, url] of urls ?? []) {
        if (!kept.has(number)) { URL.revokeObjectURL(url); urls?.delete(number); }
      }
    }
    for (const number of this.#asked.get(id)?.keys() ?? []) if (!kept.has(number)) this.#asked.get(id)?.delete(number);
    for (const number of this.#meshes.get(id)?.keys() ?? []) if (!kept.has(number)) this.#meshes.get(id)?.delete(number);
    this.#keepViews(id, (number) => kept.has(number));
  }

  /**
   * The other views' PNG files of a plugin's passes that `keep` keeps,
   * the others let go.
   * @param {string} id
   * @param {(number: number) => boolean} keep
   */
  #keepViews(id, keep) {
    const urls = this.#viewPngs.get(id);
    for (const [key, url] of urls ?? []) {
      if (!keep(Number(key.split(':')[0]))) { URL.revokeObjectURL(url); urls?.delete(key); }
    }
  }

  /** Every plugin's images let go: another connection, or another receiver shown. */
  #dropImages() {
    this.#files.stop();
    for (const files of [this.#pngs, this.#thumbnails]) {
      for (const urls of files.values()) for (const url of urls.values()) URL.revokeObjectURL(url);
      files.clear();
    }
    this.#meshes.clear();
    this.#asked.clear();
    this.#live.clear();
    this.#chosen.clear();
    for (const urls of this.#viewPngs.values()) for (const url of urls.values()) URL.revokeObjectURL(url);
    this.#viewPngs.clear();
    this.#viewAsked.clear();
    this.#viewChosen.clear();
    this.#borders.clear();
  }

  /**
   * Ask through the stream for the PNG files of a plugin's images that this
   * interface lacks and that do not come by HTTP (byHttp), newest first, a
   * few at a time; one asked for long ago is asked again.
   * @param {string} id
   */
  #askImages(id) {
    const images = (this.#results.get(id)?.images ?? []).filter((image) => !byHttp(image));
    let asked = this.#asked.get(id);
    if (!asked) this.#asked.set(id, asked = new Map());
    const now = Date.now();
    for (const [number, at] of asked) if (now - at > ASK_AGAIN_MS) asked.delete(number);
    const held = new Set(this.#pngs.get(id)?.keys() ?? []);
    for (const number of toAsk(images, held, new Set(asked.keys()))) {
      if (this.#host.stream.sendPlugin(id, { image: number })) asked.set(number, now);
    }
  }

  /**
   * The tab of a plugin that gives images (imagesview.js).
   * @param {PluginEntry} entry
   * @param {KeptResults | undefined} kept
   */
  #drawImages(entry, kept) {
    const view = this.#imagesView ??= new ImagesView({
      choose: (number) => {
        if (this.#tab === null) return;
        this.#chosen.set(this.#tab, number);
        this.#viewChosen.set(this.#tab, null);     // another pass shows in its first view, as the mock-ups did
        this.#drawBody();
      },
      save: (number) => { if (this.#tab !== null) this.#host.stream.sendPlugin(this.#tab, { save: number }); },
      adjust: (key, by) => {
        if (this.#tab === null) return;
        this.#host.stream.sendPlugin(this.#tab, { adjust: { key, shift: by.shift, slant_ppm: by.slantPpm } });
      },
      foot: (foot) => { this.#imagesFoot = foot; this.#drawBody(); },
      view: (view) => {
        if (this.#tab === null) return;
        this.#viewChosen.set(this.#tab, view);
        this.#drawBody();
      },
      borders: () => {
        if (this.#tab === null) return;
        this.#borders.set(this.#tab, !this.#bordersShown(this.#tab));
        this.#drawBody();
      },
      shows: (shows) => {
        this.#passShows = shows;
        this.#drawBody();
      },
    });
    if (!this.#body.classList.contains('with-images') || this.#body.firstChild !== view.element) {
      this.#body.classList.remove('with-map', 'sat-views', 'with-switch');
      this.#body.classList.add('with-images');
      this.#body.replaceChildren(view.element);
      this.#keys.body = 'images';
    }
    const images = kept ? kept.images : [];
    const chosen = keepChosen(this.#chosen.get(entry.id) ?? null, images);
    this.#chosen.set(entry.id, chosen);
    const lines = (kept ? kept.messages : []).slice(-JOURNAL_LINES).reverse()
      .map((message) => journalLine(message, this.#units));
    const linesKey = JSON.stringify([entry.id, lines]);
    if (linesKey !== this.#imagesJournal.key) {
      this.#imagesJournal = { key: linesKey, element: this.#journal(lines, entry.id) };
    }
    const live = this.#live.get(entry.id);
    this.#askImages(entry.id);
    const passes = PASSES_PLUGINS.includes(entry.id);
    const viewChosen = this.#viewChosen.get(entry.id) ?? null;
    const borders = passes && this.#bordersShown(entry.id);
    if (passes) this.#askView(entry.id, chosen, viewChosen, borders, images, live?.fields ?? {});
    const full = this.#full && !ONE_VIEW.matches;
    const shown = passes ? shownPass(chosen, activity(live?.fields ?? {}), images)
      : shownImage(chosen, live?.image ?? null, images);
    this.#wantFiles(entry.id, images, shown.kind === 'chosen' || shown.kind === 'latest'
      ? { image: shown.image, view: passView(shown.image, viewChosen), lines: borders,
        map: passes && (full || this.#passShows === 'map') } : null);
    const map = passes ? this.#passMap(entry, chosen, images, live?.fields ?? {}) : null;
    view.update({ pluginId: entry.id, images, live: live?.image ?? null, liveFields: live?.fields ?? {}, chosen,
      urls: this.#pngs.get(entry.id) ?? new Map(), thumbnails: this.#thumbnails.get(entry.id) ?? new Map(),
      problem: this.#pluginState(entry.id)?.imageProblem ?? null,
      problemNumber: this.#pluginState(entry.id)?.imageProblemNumber ?? null,
      foot: this.#imagesFoot, journal: this.#imagesJournal.element, passes, view: viewChosen, borders,
      map: map ? map.element : null, full, shows: this.#passShows,
      viewUrls: new Map([...this.#viewPngs.get(entry.id) ?? []].map(([key, url]) => [key.split(':')[1], url])) });
  }

  /**
   * The plugin's map in Meteor-M's tab, the pass shown laid on it, its
   * composite by its mesh, while this interface holds both.
   * @param {PluginEntry} entry
   * @param {number | null} chosen
   * @param {import('./stream.js').PluginImage[]} images
   * @param {Record<string, unknown>} fields
   */
  #passMap(entry, chosen, images, fields) {
    const map = this.#pluginMap(entry);
    map.setAircraft([], new Map());
    const shown = shownPass(chosen, activity(fields), images);
    const image = shown.kind === 'none' ? null : shown.image;
    const url = image ? this.#pngs.get(entry.id)?.get(image.number) : undefined;
    const mesh = image ? this.#meshes.get(entry.id)?.get(image.number) : undefined;
    map.setRaster(image && url && mesh ? { key: `${entry.id}:${image.number}`, url, width: image.width,
      height: image.height, mesh } : null);
    return map;
  }

  /**
   * The map, set for a plugin's own: its background, rings, dimming,
   * labels and tracks, as its settings have them, without a satellite's
   * orbit.
   * @param {PluginEntry} entry
   */
  #pluginMap(entry) {
    const map = this.#mapView();
    map.setKind(entry.id === NAVTEX_ID || entry.id === ACARS_ID ? 'far' : 'near');
    map.setOrbit([], []);
    map.setNames(entry.entityNames.several);
    const { mapSettings } = this.#host;
    mapSettings.setPlugin(entry.id, entry.name, entry.trackS);
    map.setLegend([]);
    const { rings, colour, dim, labels, tracks: trackLength } = mapSettings.preferences(entry.id);
    map.setDistances(this.#units.distance, rings, colour);
    map.setDisplay(DIMMING[dim], labels, trackSeconds(trackLength, entry.trackS));
    map.setBackground(this.#backgroundOf(entry.id));
    return map;
  }

  /**
   * Whether a plugin's tab draws its passes' coastlines and borders: as
   * Borders was pressed there, else as its setting says, on by default.
   * @param {string} id
   * @returns {boolean}
   */
  #bordersShown(id) {
    return this.#borders.get(id) ?? this.#pluginState(id)?.settings[LINES_SETTING] !== false;
  }

  /**
   * The files that the tab wants by HTTP, those no longer wanted ended.
   * @param {string} id
   * @param {import('./stream.js').PluginImage[]} images
   * @param {{image: import('./stream.js').PluginImage, view: string, lines: boolean, map: boolean} | null} shown
   */
  #wantFiles(id, images, shown) {
    const radio = this.#shownRadio();
    if (radio === null) return;       // an engine older than them
    const files = wantedFiles(images, shown, (number, view) => (view === THUMBNAIL_VIEW
      ? this.#thumbnails.get(id)?.has(number) : view === FIRST_VIEW ? this.#pngs.get(id)?.has(number)
        : this.#viewPngs.get(id)?.has(`${number}:${view}`)) === true);
    this.#files.want(files.map((file) => ({ radio, plugin: id, ...file })));
  }

  /**
   * What the pass shown lacks, asked for through the stream, one at a
   * time, again after a while: its mesh, for the map, when its files come by
   * HTTP, else its view, then its overlay while Borders is on; the other
   * passes' views let go.
   * @param {string} id
   * @param {number | null} chosen
   * @param {string | null} viewChosen
   * @param {boolean} borders
   * @param {import('./stream.js').PluginImage[]} images
   * @param {Record<string, unknown>} fields
   */
  #askView(id, chosen, viewChosen, borders, images, fields) {
    const shown = shownPass(chosen, activity(fields), images);
    const image = shown.kind === 'none' ? null : shown.image;
    this.#keepViews(id, (number) => number === image?.number);
    if (!image) return;
    const view = passView(image, viewChosen);
    const lacked = byHttp(image) ? [image.placed && !this.#meshes.get(id)?.has(image.number) ? MESH_VIEW : '']
      : [view && view !== image.views[0] ? view : '', borders && image.overlayBytes ? OVERLAY_VIEW : ''];
    const wanted = lacked.filter((name) => name && !this.#viewPngs.get(id)?.has(`${image.number}:${name}`));
    if (!wanted.length) return;
    const key = `${image.number}:${wanted[0]}`;
    const asked = this.#viewAsked.get(id);
    const now = Date.now();
    if (asked && asked.key === key && now - asked.at <= ASK_AGAIN_MS) return;
    if (this.#host.stream.sendPlugin(id, { image: image.number, view: wanted[0] })) {
      this.#viewAsked.set(id, { key, at: now });
    }
  }

  /** The body leaves a plugin's images for another tab's. */
  #leaveImages() {
    if (!this.#body.classList.contains('with-images')) return;
    this.#body.classList.remove('with-images');
    this.#body.replaceChildren();
    this.#keys.body = '';
  }

  /**
   * An engine's refusal of a plugin message, under Decode's lines.
   * @param {string} message
   */
  refused(message) {
    this.#note.textContent = `Refused: ${message}`;
    this.#note.hidden = false;
    // A start refused opens no tab: a start made later elsewhere leaves this interface's screen as it is.
    this.#pending = null;
    if (this.#describing?.sentFrom != null) {
      // The described protocol that Save sent: its card stays, with what was typed, and says why.
      this.#describing.sentFrom = null;
      this.#describedStatus(`Refused: ${message}`);
    }
    if (this.#panel.hidden) return;
    // A refused change leaves the engine's state as it was, which sends none: the controls go back to it now.
    this.#keys.settings = '';
    this.#drawSettings();
    const note = /** @type {HTMLElement | null} */ (this.#panel.querySelector('#pane-settings-note'));
    if (note) {
      note.textContent = `Refused: ${message}`;
      note.hidden = false;
    }
  }

  /**
   * The menu opens: a pane over the whole window, under which the menu would
   * lie unseen, gives way, folded on one view and beside the spectrum
   * otherwise.
   */
  giveWay() {
    if (!document.documentElement.classList.contains('pane-full')) return;
    if (ONE_VIEW.matches) this.#fold(true);
    else {
      this.#full = false;
      this.#redraw();
    }
  }

  /** @param {AntennaPosition | null} position  the antenna's, for the maps */
  setAntennaPosition(position) {
    this.#antenna = position;
    this.#map?.setAntenna(position);
    this.#satSettings.setPosition(position);
  }

  /**
   * The names that the user gave the plugins' entities, for every interface.
   * @param {Record<string, string>} names  by their plugin and key (nameKey)
   */
  setEntityNames(names) {
    this.#entityNames = names;
    this.#drawBody();
  }

  /** @param {import('./stream.js').LoraKeys} keys  the keys typed for LoRa, by name and kind */
  setLoraKeys(keys) {
    this.#loraKeys.setState(keys);
    // The outputs' note alone: the settings drawn again would take the focus from the keys' buttons.
    const note = /** @type {HTMLElement | null} */ (this.#panel.querySelector('#pane-keys-note'));
    if (note) note.hidden = !this.#loraKeys.held;
  }

  /** The connection was lost: the keys' form tells it, if it waited for an answer. */
  connectionLost() {
    this.#loraKeys.lost();
  }

  /** @param {string} message  why the engine refused a key's change */
  loraKeysRefused(message) {
    this.#loraKeys.refused(message);
  }

  /** @param {string} message  the engine's refusal of the antenna's position */
  antennaRefused(message) {
    this.#satSettings.positionRefused(message);
  }

  /** @param {MapTiles} tiles  each plugin's map's background */
  setMapTiles(tiles) {
    this.#tiles = tiles;
    this.#drawBody();
  }

  /**
   * The tiles of ``plugin``'s map, or null for the offline map.
   * @param {string} plugin
   * @returns {MapBackground | null}
   */
  #backgroundOf(plugin) {
    if (!this.#tiles) return null;
    const { key, attribution, minZoom, maxZoom } = mapBackgroundOf(this.#tiles, plugin);
    return key && attribution ? { key, attribution, minZoom, maxZoom } : null;
  }

  /**
   * The units that the results and the maps show; the maps' range rings and their colour, each plugin's, changed
   * with them or alone.
   * @param {Units} units
   */
  setUnits(units) {
    this.#units = units;
    this.#drawBody();
  }

  /**
   * The band plan in use's entries that name a plugin, for the suggestion.
   * @param {Decoded[]} decoded
   */
  setPlan(decoded) {
    this.#decoded = decoded;
    this.#drawChips();
  }

  /**
   * Where the receiver shown listens, as the line under the frequency
   * follows it: the suggestion's buttons follow.
   * @param {Reach | null} reach
   */
  setReach(reach) {
    this.#reach = reach;
    this.#drawChips();
  }

  /**
   * This interface's Suggestions switch.
   * @param {boolean} on
   */
  setSuggesting(on) {
    this.#suggesting = on;
    this.#drawChips();
  }

  /** A gesture that the reservation refused: the lock's chip pulses. */
  pulse() {
    const chip = this.#chips.querySelector('.lock');
    if (!chip) return;
    chip.classList.remove('pulse');
    void /** @type {HTMLElement} */ (chip).offsetWidth;      // starts the animation again
    chip.classList.add('pulse');
  }

  /**
   * The VFO's DRM state, or null outside DRM: its Journaline pages give the
   * DRM tab, which appears without opening the pane, or changing the tab
   * that shows, and goes with them.
   * @param {DrmState | null} drm
   */
  setDrm(drm) {
    const had = this.#tabIds();
    this.#drm = drm;
    const slideshow = this.#drmSlideEntry();
    if (this.#drmSlide && this.#drmSlide.service !== slideshow?.service) this.#dropDrmSlide();
    const views = drmViews(hasPages(drm), hasSlides(drm));
    if (views.length && !views.includes(this.#drmView)) this.#drmView = views[0];
    const services = hasPages(drm) ? /** @type {DrmState} */ (drm).journaline : [];
    if (!services.some((entry) => entry.service === this.#drmService)) {
      // Another station, or none: its pages and the path through them go.
      this.#drmService = services.length ? services[0].service : null;
      this.#drmPath = [];
      this.#drmPages.clear();
      this.#drmAsked = '';
    }
    const ids = this.#tabIds();
    if (!had.length && ids.length) {
      this.#folded = true;      // the handle alone, until a press opens the pane
      this.#tab = ids[0];
    } else if (this.#tab === DRM_TAB && !ids.includes(DRM_TAB)) {
      this.#tab = ids[0] ?? null;
    }
    this.#redraw();
  }

  /**
   * The engine's answer for a Journaline page.
   * @param {DrmPageAnswer} answer
   */
  setDrmPage(answer) {
    if (answer.service !== this.#drmService) return;
    this.#drmPages.set(`${answer.service}:${answer.id}`, answer.page);
    if (this.#tab === DRM_TAB) { this.#drawHead(); this.#drawBody(); }
  }

  /**
   * The engine's answer for a slideshow's image: null when it shows none
   * any more, or its bytes were no image.
   * @param {DrmSlide | null} slide
   * @param {number} service
   * @param {number} frequencyHz  the VFO's, which a saved image's name gives
   */
  setDrmSlide(slide, service, frequencyHz) {
    const entry = this.#drmSlideEntry();
    if (!entry || entry.service !== service) return;
    if (!slide) {
      this.#dropDrmSlide();
    } else if (slide.id !== this.#drmSlide?.id) {
      this.#dropDrmSlide();
      const url = URL.createObjectURL(new Blob([slide.bytes], { type: MIME[slide.kind] }));
      this.#drmSlide = { service, id: slide.id, url, name: slideName(slide.kind, new Date(), frequencyHz) };
      this.#drmSlideAsked = `${service}:${slide.id}`;
    }
    if (this.#tab === DRM_TAB) { this.#drawHead(); this.#drawBody(); }
  }

  /** Let the image held go: its object URL is revoked. */
  #dropDrmSlide() {
    if (this.#drmSlide) URL.revokeObjectURL(this.#drmSlide.url);
    this.#drmSlide = null;
    this.#drmSlideAsked = '';
  }

  /** Show the DRM tab, as a press in the chip's details asks. */
  showDrm() {
    if (!this.#tabIds().includes(DRM_TAB)) return;
    this.#tab = DRM_TAB;
    this.#folded = false;
    this.#settingsOpen = false;
    this.#redraw();
  }

  /**
   * The satellites listed, for the satellites' tab and settings.
   * @param {SatellitesState} state
   */
  setSatellites(state) {
    this.#satellites = state;
    this.#satSettings.setState(state);
    if (this.#tab === SATELLITES_ID) { this.#drawHead(); this.#drawBody(); }
    this.#drawChips();      // a downlink followed may gain or lose its use
  }

  /**
   * The radio shown's Follow: the satellites' table says which it follows.
   * @param {FollowState} follow
   */
  setFollow(follow) {
    const changed = follow.number !== this.#follow.number || follow.frequencyHz !== this.#follow.frequencyHz;
    this.#follow = follow;
    if (changed && this.#tab === SATELLITES_ID) this.#drawBody();
    if (changed) this.#drawChips();     // the suggestion of a plugin that decodes the downlink followed
  }

  /**
   * The engine refused a Follow: why, above the satellites' table, for a while.
   * @param {string} message
   */
  followRefused(message) {
    this.#followNote = `Refused: ${message}.`;
    clearTimeout(this.#followNoteTimer);
    this.#followNoteTimer = window.setTimeout(() => { this.#followNote = ''; this.#drawBody(); }, 8000);
    this.#drawBody();
  }

  /**
   * The schedule: the Auto boxes, the timeline's passes, an open pass's
   * card, the notices and the satellites' settings follow it.
   * @param {import('./stream.js').ScheduleState} schedule
   */
  setSchedule(schedule) {
    this.#schedule = schedule;
    this.#satSettings.auto.setSchedule(schedule);
    if (this.#tab === SATELLITES_ID) this.#drawBody();
    this.#drawPassCard();
  }

  /**
   * The engine refused a schedule message: why, above the satellites' table and in their settings, for a while.
   * @param {string} message
   */
  scheduleRefused(message) {
    this.#satShape = '';        // an Auto box ticked goes back as it was
    this.#satSettings.auto.refused(message);
    this.followRefused(message);
  }

  /**
   * The minute's notice of a pass that takes the receiver shown, for the status line.
   * @returns {{text: string, pass: import('./stream.js').SchedulePass} | null}
   */
  scheduleNotice() {
    const now = Date.now() / 1000;
    const pass = noticedPass(this.#schedule, this.#shownRadio());
    return pass ? { text: noticeText(pass, now), pass } : null;
  }

  /**
   * The scheduled pass that holds the receiver shown while its Follow is stopped, for the status line: what it
   * says, the pass, for Skip, and whether Follow can take it up again.
   * @returns {{text: string, pass: import('./stream.js').SchedulePass, follows: boolean} | null}
   */
  unfollowedPass() {
    const shown = this.#shownRadio();
    const held = this.#radios?.radios.find((one) => one.id === shown)?.pass;
    // Ended at the set: the pass gives the receiver back at once.
    if (!held || shown === null || this.#follow.number !== null || this.#follow.ended === 'set') return null;
    const pass = scheduledPass(this.#schedule, held.number, held.riseS);
    if (!pass || pass.imaging || pass.state !== 'scheduled') return null;
    return { text: unfollowedText(held, shown), pass, follows: this.#pluginState(SATELLITES_ID)?.state === 'running' };
  }

  /** Once a second while a pass's notice runs: the satellites' tab's countdown. */
  scheduleTick() {
    if (this.#tab === SATELLITES_ID) this.#drawBody();
  }

  /**
   * Skip a pass, from its notice.
   * @param {import('./stream.js').SchedulePass} pass
   */
  skipPass(pass) {
    this.#host.stream.schedule(passCommand(pass, false));
  }

  /**
   * The notice of a satellite's rise within five minutes, while none is
   * followed and the satellites' plugin runs on the receiver shown, for the
   * status line: what it says, and the downlink that its Follow takes.
   * @returns {{number: number, name: string, text: string, downlinkHz: number | null} | null}
   */
  satelliteNotice() {
    if (this.#pluginState(SATELLITES_ID)?.state !== 'running') return null;
    const kept = this.#results.get(SATELLITES_ID);
    const entities = kept ? kept.entities : [];
    const now = Date.now() / 1000;
    const notice = noticeOf(entities, this.#follow, now);
    if (!notice) return null;
    const row = satelliteRows(entities, this.#host.downlinkPicks(), this.#follow, now)
      .find((one) => one.number === notice.number);
    return row && row.follow === 'follow' ? { ...notice, downlinkHz: row.downlinkHz } : null;
  }

  /** @param {ElementsImport} outcome  an import of orbital elements that this interface asked for */
  elementsImported(outcome) {
    this.#satSettings.imported(outcome);
  }

  /**
   * The engine refused a satellite or satellite_elements message.
   * @param {'satellite' | 'satellite_elements'} command
   * @param {string} message
   */
  satelliteRefused(command, message) {
    this.#satSettings.refused(command, message);
  }

  /** The shown tab's plugin, if the pane shows. */
  #shown() {
    return !this.#pane.hidden && this.#tab !== null;
  }

  /** @returns {string[]} the plugins that have a tab, in the hello's order */
  #activeIds() {
    const state = this.#state;
    if (!state) return [];
    return this.#entries.filter((entry) => isActive(state.plugins.find((one) => one.id === entry.id)))
      .map((entry) => entry.id);
  }

  /** @returns {string[]} the tabs' ids: the plugins' that have one, then the DRM tab's if it has data to show */
  #tabIds() {
    return this.#hasDrm() ? this.#activeIds().concat(DRM_TAB) : this.#activeIds();
  }

  /** Whether the DRM station shown sends pages or slides that the DRM tab shows. */
  #hasDrm() {
    return hasPages(this.#drm) || hasSlides(this.#drm);
  }

  /** @param {string} id */
  #entry(id) {
    return this.#entries.find((entry) => entry.id === id);
  }

  /** @param {string} id */
  #tracksOf(id) {
    let tracks = this.#tracks.get(id);
    if (!tracks) this.#tracks.set(id, tracks = new Map());
    return tracks;
  }

  /** @param {string} id */
  #pluginState(id) {
    return this.#state?.plugins.find((one) => one.id === id);
  }

  /** The receiver shown's number, or null with an engine of one receiver. */
  #shownRadio() {
    return this.#radios ? this.#radios.shown : null;
  }

  #redraw() {
    this.#drawDecode();
    this.#applyLayout();
    this.#drawTabs();
    this.#drawHead();
    this.#drawBody();
    this.#drawSettings();
    this.#drawHandle();
    this.#drawChips();
  }

  // Decode.

  /** A press on what the pane draws again began: what it lands on stays until it ends. */
  #startPress() {
    window.clearTimeout(this.#pressTimer);
    this.#pressOn = { tab: this.#tab, radio: this.#shownRadio() };
    this.#pressTimer = window.setTimeout(() => this.#endPress(), PRESS_HOLD_MS);
  }

  /** The press ended: what waited for it is drawn again, after its click's own drawing. */
  #endPress() {
    if (!this.#pressTimer) return;
    window.clearTimeout(this.#pressTimer);
    this.#pressTimer = 0;
    window.setTimeout(() => { this.#redraw(); this.#drawPassCard(); }, 0);
  }

  #drawDecode() {
    if (this.#pressTimer) return;     // drawn once the press ends (#endPress)
    const radios = this.#radios ? this.#radios.radios : [];
    const shown = this.#shownRadio();
    // The private family's plugins last, under their heading (decodeOrder).
    const lines = decodeOrder(this.#entries).map((entry) => {
      const state = this.#pluginState(entry.id);
      // A plugin that runs on another receiver says where, from the radios' list.
      const elsewhere = radios.find((radio) => radio.id !== shown && radio.plugins.includes(entry.id));
      const words = isActive(state) ? stateText(state, shown !== null && radios.length > 1 ? shown : null,
        this.#state?.holder === entry.id)
        : elsewhere ? { text: `Running on receiver ${elsewhere.id}${elsewhere.reserved === entry.id ? ', reserved' : ''}`,
          kind: /** @type {const} */ ('ok') } : stateText(undefined, null, false);
      const choices = this.#choosing === entry.id
        ? startChoices(entry, state, radios, this.#host.sourceTunes(), this.#entries, this.#host.radioLabel) : null;
      const held = choices ? this.#held(entry, state) : null;
      return { entry, state, words, elsewhere: elsewhere ? elsewhere.id : null, choices, held,
        listed: held !== null && this.#listing === entry.id };
    });
    const key = JSON.stringify(lines.map((line) => [line.entry.id, line.words, line.elsewhere, line.choices,
      line.state ? line.state.frequencyHz : null, line.held, line.listed]));
    const choicesOf = this.#focusChoices;
    this.#focusChoices = null;
    if (key === this.#keys.decode) return;
    this.#keys.decode = key;
    if (!this.#entries.length) {
      this.#list.replaceChildren(el('li', 'note', 'This engine offers no decoder.'));
      return;
    }
    // The button that has the focus keeps it as the lines are drawn again, by its plugin and action.
    const active = document.activeElement;
    const focused = active instanceof HTMLElement && this.#list.contains(active) && active.dataset.action
      ? { plugin: active.closest('li[data-plugin]')?.getAttribute('data-plugin'), action: active.dataset.action,
        how: active.dataset.how, radio: active.dataset.radio } : null;
    /** @type {HTMLElement[]} */
    const items = [];
    let privateHead = false;
    for (const line of lines) {
      if (line.entry.family === 'private' && !privateHead) {
        privateHead = true;
        items.push(el('li', 'decode-section', 'Private correspondence'), el('li', 'note decode-note', PRIVATE_LAW));
      }
      items.push(this.#decodeLine(line));
    }
    // The lines between two headings make one block: its first and last round its corners.
    items.forEach((item, at) => {
      if (!item.classList.contains('decode-line')) return;
      item.classList.toggle('first', !items[at - 1]?.classList.contains('decode-line'));
      item.classList.toggle('last', !items[at + 1]?.classList.contains('decode-line'));
    });
    this.#list.replaceChildren(...items);
    const opened = choicesOf === null ? null
      : this.#list.querySelector(`li[data-plugin="${CSS.escape(choicesOf)}"] [data-action="start"]:not(:disabled)`);
    if (opened instanceof HTMLElement) { opened.focus(); return; }
    if (!focused?.plugin) return;
    const line = this.#list.querySelector(`li[data-plugin="${CSS.escape(focused.plugin)}"]`);
    const same = [...(line?.querySelectorAll('button[data-action]') ?? [])].find((b) => b instanceof HTMLElement
      && b.dataset.action === focused.action && b.dataset.how === focused.how && b.dataset.radio === focused.radio);
    if (same instanceof HTMLElement) same.focus();
  }

  /**
   * A decoder's line (scoping.md, 2026-12-19): its icon, its name, its state
   * and input, Show while it runs, and its switch, which starts it where one
   * choice alone is open, asks where otherwise, and stops it. On another
   * receiver alone, its switch stays on, greyed: Show leads there. Its
   * choices end, on this computer, with "On a recording…" while the
   * recordings folder holds one that it may decode, which lists them
   * (plugins.md, Where decoding a recording stands).
   * @param {{entry: PluginEntry, state: PluginState | undefined, words: {text: string, kind: string},
   *   elsewhere: number | null, choices: import('./plugins.js').StartChoice[] | null,
   *   held: import('./plugins.js').RecordingsHeld | null, listed: boolean}} line
   * @returns {HTMLElement}
   */
  #decodeLine(line) {
    const { entry, state, words } = line;
    const runs = isActive(state);
    const item = el('li', 'decode-line');
    item.dataset.plugin = entry.id;
    const lead = decoderIcon(entry.id);
    lead.classList.add('lead');
    const sub = el('div', 'decode-sub');
    if (words.kind !== 'off') sub.append(el('span', `state ${words.kind}`, words.text));
    sub.append(el('span', '', inputText(entry, state)));
    const text = el('div', 'decode-text');
    text.append(el('b', '', entry.name), sub);
    const actions = el('div', 'actions');
    if (runs || line.elsewhere !== null) {
      const show = el('button', 'link', 'Show');
      show.type = 'button';
      show.dataset.action = 'show';
      show.setAttribute('aria-label', `Show ${entry.name}`);
      actions.append(show);
    }
    const toggle = el('button', `switch${words.kind === 'wait' ? ' wait' : ''}${line.choices ? ' asking' : ''}`);
    toggle.type = 'button';
    toggle.dataset.action = 'toggle';
    toggle.setAttribute('role', 'switch');
    toggle.setAttribute('aria-checked', String(runs || line.elsewhere !== null));
    toggle.setAttribute('aria-label', `Run ${entry.name}`);
    if (!runs && line.elsewhere !== null) {
      toggle.disabled = true;
      toggle.title = `It runs on receiver ${line.elsewhere}: Show leads there.`;
    } else if (!runs) {
      toggle.setAttribute('aria-expanded', String(line.choices !== null));
    }
    const track = el('span', 'track');
    track.append(el('span', 'knob'));
    toggle.append(track);
    actions.append(toggle);
    item.append(lead, text, actions);
    if (line.choices) {
      const card = el('div', 'start-choices');
      card.append(el('p', 'note', 'Where it starts, and what happens there:'));
      for (const choice of line.choices) {
        const row = el('div', 'start-choice');
        const b = el('button', 'btn', choice.label);
        b.type = 'button';
        b.dataset.action = 'start';
        b.dataset.how = choice.action ?? '';
        b.dataset.radio = choice.radio === null ? '' : String(choice.radio);
        b.disabled = choice.action === null;
        row.append(b, el('span', 'note', choice.text));
        card.append(row);
      }
      if (line.held) card.append(...this.#recordingChoice(entry, line.held, line.listed));
      const cancel = el('button', 'link', 'Cancel');
      cancel.type = 'button';
      cancel.dataset.action = 'cancel';
      card.append(cancel);
      item.append(card);
    }
    return item;
  }

  /**
   * The start's recording choice, and the recordings it lists once pressed,
   * each with its Decode.
   * @param {PluginEntry} entry
   * @param {import('./plugins.js').RecordingsHeld} held
   * @param {boolean} listed
   * @returns {HTMLElement[]}
   */
  #recordingChoice(entry, held, listed) {
    const row = el('div', 'start-choice');
    const b = el('button', 'btn', 'On a recording…');
    b.type = 'button';
    b.dataset.action = 'recordings';
    b.setAttribute('aria-pressed', String(listed));
    row.append(b, el('span', 'note', 'Decodes an I/Q recording of the folder, as fast as it reads, '
      + 'the receiver left as it is.'));
    if (!listed) return [row];
    const at = held.frequencyHz === null ? null : `${formatFrequency(held.frequencyHz)} MHz`;
    const title = `I/Q recordings that ${at ? `hold ${at}` : `${entry.name} can decode`}`;
    const list = el('ul', 'start-recordings');
    list.setAttribute('aria-label', title);
    for (const file of held.files) {
      const { when, what } = recordingRow(file);
      const item = el('li');
      const text = el('div', 'what');
      text.append(el('b', '', when), el('span', '', what));
      const decode = el('button', 'btn', 'Decode');
      decode.type = 'button';
      decode.dataset.action = 'decode-recording';
      decode.dataset.how = file.name;
      decode.setAttribute('aria-label', `Decode the recording of ${when}`);
      item.append(text, decode);
      list.append(item);
    }
    const nodes = [row, el('p', 'start-recordings-head', title), list];
    if (held.others) {
      nodes.push(el('p', 'note', `${held.others} other I/Q recording${held.others === 1 ? '' : 's'} `
        + `${held.others === 1 ? 'does' : 'do'} not hold ${at ?? 'what it decodes'}.`));
    }
    return nodes;
  }

  /**
   * The clock of a plugin's results (resultsClock): the recording's while it
   * decodes one, the wall clock otherwise.
   * @param {string} id
   * @returns {number}  Unix time
   */
  #clock(id) {
    return resultsClock(this.#results.get(id), Boolean(this.#pluginState(id)?.recording), Date.now() / 1000);
  }

  /**
   * The recordings that a decoder may decode, on this computer's interface,
   * once the list came; null when it holds none.
   * @param {PluginEntry} entry
   * @param {PluginState | undefined} state
   * @returns {import('./plugins.js').RecordingsHeld | null}
   */
  #held(entry, state) {
    if (this.#host.stream.remote || this.#recordings === null) return null;
    const held = recordingsHeld(entry, state, this.#recordings.files);
    return held && held.files.length ? held : null;
  }

  /**
   * Show one of Decode's tabs, the decoders or their options.
   * @param {string} name
   */
  #showDecodeTab(name) {
    for (const tab of this.#decodeTabs) tab.setAttribute('aria-pressed', String(tab.dataset.decodeTab === name));
    for (const panel of /** @type {NodeListOf<HTMLElement>} */ (document.querySelectorAll('[data-decode-panel]'))) {
      panel.hidden = panel.dataset.decodePanel !== name;
    }
  }

  /** @param {Event} event */
  #onDecodeClick(event) {
    const button = /** @type {HTMLButtonElement | null} */ (/** @type {Element} */ (event.target)
      .closest('button[data-action]'));
    const line = button?.closest('li[data-plugin]');
    if (!button || !(line instanceof HTMLElement) || !line.dataset.plugin) return;
    const id = line.dataset.plugin;
    this.#note.hidden = true;
    const action = button.dataset.action;
    if (action === 'toggle') {
      this.#toggle(id);
    } else if (action === 'cancel') {
      this.#choosing = null;
      this.#listing = null;
      this.#drawDecode();
      const toggle = this.#list.querySelector(`li[data-plugin="${CSS.escape(id)}"] [data-action="toggle"]`);
      if (toggle instanceof HTMLElement) toggle.focus();
    } else if (action === 'show') {
      this.#showPlugin(id);
    } else if (action === 'start') {
      const how = button.dataset.how;
      const radio = button.dataset.radio ? Number(button.dataset.radio) : null;
      if (how === 'reserve' || how === 'run') this.#startOn(id, radio, how);
    } else if (action === 'recordings') {
      this.#listing = this.#listing === id ? null : id;
      this.#drawDecode();
    } else if (action === 'decode-recording' && button.dataset.how) {
      this.#decodeRecording(id, button.dataset.how);
    }
  }

  /**
   * A decoder's switch pressed: it stops the decoder that runs on the receiver
   * shown, closes the choices that it opened, starts the decoder where one
   * choice alone is open, on the receiver shown and reserving nothing, and
   * opens the choices otherwise, whose first takes the focus: a reservation,
   * which tunes the receiver, is always said before it is made.
   * @param {string} id
   */
  #toggle(id) {
    const entry = this.#entries.find((one) => one.id === id);
    const state = this.#pluginState(id);
    if (!entry) return;
    if (isActive(state)) {
      this.#stop(id);
      return;
    }
    if (this.#choosing === id) {
      this.#choosing = null;
      this.#listing = null;
      this.#drawDecode();
      return;
    }
    const radios = this.#radios ? this.#radios.radios : [];
    const open = startChoices(entry, state, radios, this.#host.sourceTunes(), this.#entries, this.#host.radioLabel)
      .filter((choice) => choice.action !== null);
    const only = open.length === 1 && this.#held(entry, state) === null ? open[0] : null;
    if (only?.action === 'run' && (only.radio === null || only.radio === this.#shownRadio())) {
      this.#startOn(id, only.radio, 'run');
      return;
    }
    this.#choosing = id;
    this.#listing = null;
    this.#focusChoices = id;
    this.#drawDecode();
  }

  /**
   * Start a decoder on a recording of the folder, on the receiver shown,
   * and open its tab once it runs; the engine says why it refuses one.
   * @param {string} id
   * @param {string} name  the recording's data file, as the list names it
   */
  #decodeRecording(id, name) {
    if (this.#host.stream.sendPlugin(id, { run: true, recording: name })) {
      this.#choosing = null;
      this.#listing = null;
      this.#pending = id;
      this.#host.openMenu(null);
    }
  }

  /**
   * Start a decoder on a receiver, shown first, and open its tab once it runs.
   * @param {string} id
   * @param {number | null} radio  null with an engine of one receiver
   * @param {'reserve' | 'run'} how
   */
  #startOn(id, radio, how) {
    if (radio !== null && radio !== this.#shownRadio()) this.#host.stream.showRadio(radio);
    // The engine takes the messages in order: the plugin starts on the radio just shown.
    if (this.#host.stream.sendPlugin(id, how === 'reserve' ? { reserve: true } : { run: true })) {
      this.#choosing = null;
      this.#pending = id;
      this.#host.openMenu(null);
    }
  }

  /**
   * Stop a plugin on the receiver shown, that one alone. Its tab, the one
   * shown, gives way to the next as a browser's does (nextTab), shown at
   * once, its receiver with it should another run it; with none left, the
   * pane closes as the plugin stops.
   * @param {string} id
   */
  #stop(id) {
    const tabs = id === this.#tab && this.#shown() ? this.#tabList() : [];
    const key = nextTab(tabs.map((tab) => tab.key), tabKey(this.#shownRadio(), id));
    const next = tabs.find((tab) => tab.key === key);
    if (!this.#host.stream.sendPlugin(id, { run: false }) || !next) return;
    if (next.tab) {
      this.#tab = next.tab.id;
      this.#redraw();
    } else if (next.other) {
      // The engine takes the messages in order: the plugin stops on the radio it ran on.
      this.#showPlugin(next.other.id, next.other.radio);
    }
  }

  /**
   * Show a plugin's tab, on the receiver that runs it: `on`, a receiver that
   * the user chose among those that run it, or the first other one.
   * @param {string} id
   * @param {number} [on]
   */
  #showPlugin(id, on) {
    const shown = this.#shownRadio();
    const radio = this.#radios?.radios.find((one) => one.id !== shown && one.plugins.includes(id)
      && (on === undefined || one.id === on));
    if ((on !== undefined || !isActive(this.#pluginState(id))) && radio) {
      this.#pending = id;
      this.#host.stream.showRadio(radio.id);
    } else {
      this.#tab = id;
      this.#folded = false;
      this.#redraw();
    }
    this.#host.openMenu(null);
  }

  // The pane.

  #currentWidth() {
    const window_ = window.innerWidth;
    const width = this.#widthPx || Math.round(window_ * 0.42);
    return Math.max(PANE_MIN_PX, Math.min(width, window_ - PANE_MIN_PX));
  }

  /** @param {number} px */
  #setWidth(px) {
    this.#widthPx = Math.max(PANE_MIN_PX, Math.min(px, window.innerWidth - PANE_MIN_PX));
    this.#applyLayout();
  }

  /** @param {PointerEvent} event */
  #dragStart(event) {
    if (event.button !== 0) return;
    this.#divider.setPointerCapture(event.pointerId);
    this.#drag = { x0: event.clientX, w0: this.#currentWidth() };
  }

  /** @param {PointerEvent} event */
  #dragMove(event) {
    if (!this.#drag) return;
    this.#setWidth(this.#drag.w0 - (event.clientX - this.#drag.x0));
  }

  /** @param {boolean} folded */
  #fold(folded) {
    this.#folded = folded;
    if (folded) this.#toggleSettings(false);
    this.#redraw();
  }

  /** Whether the pane shows, and how much of the window it takes. */
  #applyLayout() {
    const open = this.#tabIds().length > 0 && !this.#folded;
    const oneView = ONE_VIEW.matches;
    const full = open && (this.#full || oneView);
    const width = !open ? 0 : full ? window.innerWidth : this.#currentWidth();
    // The divider's range, the pane's width in pixels, follows the window's.
    const widest = String(Math.max(PANE_MIN_PX, window.innerWidth - PANE_MIN_PX));
    if (this.#divider.getAttribute('aria-valuemax') !== widest) this.#divider.setAttribute('aria-valuemax', widest);
    const key = `${open} ${full} ${width} ${oneView}`;
    if (key === this.#keys.layout) return;
    this.#keys.layout = key;
    const root = document.documentElement;
    this.#pane.hidden = !open;
    root.style.setProperty('--pane-w', `${width}px`);
    root.classList.toggle('pane-open', open);
    root.classList.toggle('pane-full', full);
    root.classList.toggle('one-view', oneView);
    this.#divider.hidden = full;
    this.#divider.setAttribute('aria-valuenow', String(width));
    this.#host.onLayout();
  }

  /** The tabs that run, the order kept for them. */
  #keepOrder() {
    this.#order = tabOrder(this.#order,
      runningTabs(this.#radios ? this.#radios.radios : null, this.#activeIds(), this.#entries));
  }

  /**
   * The tabs as drawn: the receiver shown's plugins and the other receivers',
   * whose results this interface does not follow, in the order kept, a tab
   * that the order does not have yet at the end.
   * @returns {PaneTab[]}
   */
  #tabList() {
    const shown = this.#shownRadio();
    /** @type {PaneTab[]} */
    const own = this.#activeIds().map((id) => {
      const entry = /** @type {PluginEntry} */ (this.#entry(id));
      return { key: tabKey(shown, id), tab: { id, name: entry.name, count: resultsCount(entry, this.#results.get(id)),
        shown: id === this.#tab, recording: Boolean(this.#pluginState(id)?.recording) }, other: null };
    });
    const others = elsewhereTabs(this.#radios ? this.#radios.radios : [], shown, this.#entries,
      this.#host.radioLabel).map((other) => ({ key: tabKey(other.radio, other.id), tab: null, other }));
    const place = (/** @type {string} */ key) => {
      const at = this.#order.indexOf(key);
      return at < 0 ? this.#order.length : at;
    };
    const drm = this.#hasDrm() ? [{ key: DRM_TAB, tab: { id: DRM_TAB, name: 'DRM',
      count: this.#drmCount(), shown: this.#tab === DRM_TAB, recording: false }, other: null }] : [];
    return own.concat(others).sort((a, b) => place(a.key) - place(b.key)).concat(drm);
  }

  #drawTabs() {
    if (this.#pressTimer) return;     // drawn once the press ends (#endPress)
    const all = this.#tabList();
    const oneView = ONE_VIEW.matches;
    const key = JSON.stringify([all, this.#full, oneView]);
    if (key === this.#keys.tabs) return;
    this.#keys.tabs = key;
    /** @type {HTMLElement[]} */
    const nodes = [];
    if (oneView) {
      const back = backButton('Spectrum', 'Back to the spectrum', 'pane-back');
      back.dataset.act = 'fold';
      nodes.push(back);
    }
    // The tabs, then "+" beside them, outside the tab list.
    const bar = el('div', 'pane-tablist');
    const list = el('div');
    list.setAttribute('role', 'tablist');
    list.setAttribute('aria-label', 'Decoders');
    Object.assign(list.style, { display: 'flex', alignItems: 'center', gap: '4px', flex: 'none' });
    for (const { tab, other } of all) {
      if (tab) {
        const b = el('button', 'pane-tab');
        b.type = 'button';
        b.setAttribute('role', 'tab');
        b.setAttribute('aria-selected', String(tab.shown));
        b.setAttribute('aria-controls', 'pane-body');
        if (tab.shown) b.id = 'pane-tab-shown';      // names the tab panel (index.html)
        b.dataset.tab = tab.id;
        b.append(el('span', '', tab.name), el('span', 'count', String(tab.count)));
        if (tab.recording) b.append(el('span', 'tag', 'Recording'));
        list.append(b);
        continue;
      }
      if (!other) continue;
      // Another receiver's plugin: a press shows that receiver.
      const b = el('button', 'pane-tab elsewhere');
      b.type = 'button';
      b.setAttribute('role', 'tab');
      b.setAttribute('aria-selected', 'false');
      b.title = `${other.name} on ${other.where}: show that receiver`;
      b.setAttribute('aria-label', b.title);
      b.dataset.tab = other.id;
      b.dataset.radio = String(other.radio);
      b.append(el('span', '', other.name), el('span', 'where', `Receiver ${other.radio}`));
      list.append(b);
    }
    // One tab in the Tab key's order, the one shown, and the arrow keys among them (#onTabsKey).
    const tabs = /** @type {HTMLElement[]} */ ([...list.children]);
    const current = tabs.find((b) => b.getAttribute('aria-selected') === 'true') ?? tabs[0];
    for (const b of tabs) b.tabIndex = b === current ? 0 : -1;
    const add = iconButton('plus', 'Start a decoder', 'pane-icon add');
    add.dataset.act = 'decode';
    bar.append(list, add);
    nodes.push(bar);
    if (!oneView) {
      const tools = el('div', 'pane-tools');
      const whole = iconButton(this.#full ? 'restore' : 'maximize',
        this.#full ? 'Share the window with the spectrum' : 'The whole window for the decoders');
      whole.dataset.act = 'full';
      const fold = iconButton('fold', 'Fold the decoders under the speaker');
      fold.dataset.act = 'fold';
      tools.append(whole, fold);
      nodes.push(tools);
    }
    // The tab or button that has the focus keeps it as the bar is drawn again, as the head's do (#drawHead); a
    // tab gone gives it to the tab shown.
    const active = document.activeElement;
    const focused = active instanceof HTMLElement && this.#tabs.contains(active) ? active : null;
    this.#tabs.replaceChildren(...nodes);
    if (!focused) return;
    const again = focused.dataset.tab !== undefined
      ? tabs.find((b) => b.dataset.tab === focused.dataset.tab && b.dataset.radio === focused.dataset.radio) ?? current
      : this.#tabs.querySelector(`[data-act="${CSS.escape(focused.dataset.act ?? '')}"]`);
    if (again instanceof HTMLElement) again.focus();
  }

  /**
   * The arrow keys, Home and End move the focus among the tabs, as a tab
   * list's do; Enter or Space then shows the tab focused.
   * @param {KeyboardEvent} event
   */
  #onTabsKey(event) {
    const target = event.target;
    if (!(target instanceof HTMLElement) || target.getAttribute('role') !== 'tab') return;
    const tabs = /** @type {HTMLElement[]} */ ([...this.#tabs.querySelectorAll('[role="tab"]')]);
    const at = tabs.indexOf(target);
    const to = event.key === 'ArrowRight' ? (at + 1) % tabs.length
      : event.key === 'ArrowLeft' ? (at - 1 + tabs.length) % tabs.length
        : event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : -1;
    if (at < 0 || to < 0) return;
    event.preventDefault();
    tabs[to].focus();
  }

  /** @param {Event} event */
  #onTabsClick(event) {
    const target = /** @type {Element} */ (event.target);
    const tab = /** @type {HTMLElement | null} */ (target.closest('[data-tab]'));
    // A tab held under the press (#startPress) may be gone.
    if (tab && !this.#tabList().some(({ tab: own, other }) => (tab.dataset.radio
      ? other !== null && other.id === tab.dataset.tab && String(other.radio) === tab.dataset.radio
      : own !== null && own.id === tab.dataset.tab))) return;
    if (tab && tab.dataset.tab && tab.dataset.radio) {
      this.#showPlugin(tab.dataset.tab, Number(tab.dataset.radio));
      return;
    }
    if (tab && tab.dataset.tab) {
      this.#tab = tab.dataset.tab;
      this.#redraw();
      return;
    }
    const act = /** @type {HTMLElement | null} */ (target.closest('[data-act]'))?.dataset.act;
    if (act === 'decode') {
      this.#showDecodeTab('decoders');
      this.#host.openMenu('decode');
    }
    else if (act === 'full') { this.#full = !this.#full; this.#redraw(); }
    else if (act === 'fold') {
      this.#fold(true);
      if (!this.#handle.hidden) this.#handle.focus();       // the pane went: the handle that brings it back
    }
  }

  #drawHead() {
    if (this.#pressTimer) return;     // drawn once the press ends (#endPress)
    const id = this.#tab === DRM_TAB ? null : this.#tab;
    const entry = id === null ? undefined : this.#entry(id);
    const state = id === null ? undefined : this.#pluginState(id);
    this.#drawSlots(entry, state);
    if (this.#tab === DRM_TAB) { this.#drawDrmHead(); return; }
    if (!entry || !state) {
      if (this.#keys.head !== '') { this.#keys.head = ''; this.#head.replaceChildren(); }
      return;
    }
    const holds = this.#state?.holder === entry.id;
    const recording = state.recording;
    // A recording's share read moves on in place, under the head's words.
    const words = recording && state.state === 'running' ? { text: 'Decoding a recording', kind: 'ok' }
      : stateText(state, null, holds);
    const capture = holds ? this.#host.capture() : null;
    const shown = this.#shownRadio();
    const decoded = recording ? decodedText(recording) : null;
    const where = [shown === null ? null : `Receiver ${shown}`,
      decoded ? decoded.what
        : entry.id === SATELLITES_ID ? headText(this.#satellites?.satellites ?? null,
          this.#results.get(entry.id)?.entities ?? [], Date.now() / 1000)
          : entry.id === FT8_ID ? headWhere(state, this.#host.capture()) ?? inputText(entry, state)
          : entry.id === FAX_ID && state.input === 'channel' && state.frequencyHz ? `${khz(state.frequencyHz)} kHz`
            // LoRa's, NAVTEX's and ACARS's line under the head names their channels.
            : takenInput(entry, state) === 'receiver' 
              || (entry.id === NAVTEX_ID ? frequenciesLine(state, this.#host.capture())
                : entry.id === ACARS_ID ? acarsChannelsLine(state, this.#host.capture())
                : channelsLine(state, this.#host.capture(), holds)) ? null : inputText(entry, state),
      capture ? `${(capture.centreHz / 1e6).toFixed(3)} MHz · ${(capture.rateHz / 1e6).toFixed(1)} MS/s` : null,
      state.lostS > 0 ? `${state.lostS.toFixed(1)} s of input lost` : null,
      journalStopText(state) || null, iqStopText(state) || null].filter(Boolean).join(' · ');
    const saves = [saveButton(entry, state), iqButton(entry, state)];
    const ended = this.#ended(state);
    // The saved files' sizes and the share read change in place: a head drawn
    // again would take the focus from its buttons every second.
    const key = JSON.stringify([entry.id, words, where, saves.map((save) => save && [save.pressed, save.label]),
      ended, recording !== null, entry.settings.length + entry.outputs.length, this.#settingsOpen]);
    if (key === this.#keys.head) {
      this.#updateSaves(saves);
      if (decoded) this.#updateReading(/** @type {DecodedRecording} */ (recording), decoded.read);
      return;
    }
    this.#keys.head = key;
    this.#saves.clear();
    this.#reading = null;
    const title = el('div', 'pane-title');
    title.append(el('b', '', entry.name), el('span', `state ${words.kind}`, words.text));
    if (where) title.append(el('span', 'pane-where', where));
    /** @type {HTMLElement[]} */
    const nodes = [title];
    if (decoded) {
      const read = el('span', 'pane-where', decoded.read);
      title.append(read);
      // The share read, under the head.
      const bar = el('div', 'pane-progress');
      bar.setAttribute('role', 'progressbar');
      bar.setAttribute('aria-label', 'Recording read');
      bar.setAttribute('aria-valuemin', '0');
      bar.setAttribute('aria-valuemax', '100');
      const fill = el('i');
      bar.append(fill);
      this.#reading = { read, bar };
      this.#updateReading(/** @type {DecodedRecording} */ (recording), decoded.read);
      nodes.push(bar);
    }
    for (const [at, save] of saves.entries()) {
      if (!save) continue;
      // Save, pressed while it saves, with a red dot and its size beside it.
      const act = at === 0 ? 'journal' : 'channel-iq';
      const button = el('button', 'btn pane-save', save.text);
      button.type = 'button';
      button.dataset.act = act;
      button.title = save.title;
      button.setAttribute('aria-label', save.label);
      button.setAttribute('aria-pressed', String(save.pressed));
      if (save.pressed) {
        const size = el('span', 'pane-save-size', save.size);
        size.setAttribute('aria-hidden', 'true');
        button.prepend(el('span', 'pane-save-dot'));
        button.append(size);
      }
      this.#saves.set(act, button);
      nodes.push(button);
    }
    if (ended) {
      // A recording decoded, or stopped by an error: decoded again from its start, or closed, its results with it.
      const again = el('button', 'btn', 'Decode again');
      again.type = 'button';
      again.dataset.act = 'again';
      again.setAttribute('aria-label', `Decode the recording again with ${entry.name}`);
      nodes.push(again);
    }
    const stop = el('button', 'btn', ended ? 'Close' : 'Stop');
    stop.type = 'button';
    stop.dataset.act = 'stop';
    stop.dataset.ended = String(ended);
    stop.setAttribute('aria-label', `${ended ? 'Close' : 'Stop'} ${entry.name}`);
    nodes.push(stop);
    if (entry.settings.length || entry.outputs.length) {
      const settings = iconButton('settings', `${possessive(entry.name)} settings`);
      settings.dataset.act = 'settings';
      settings.setAttribute('aria-expanded', String(this.#settingsOpen));
      settings.setAttribute('aria-controls', 'pane-settings');
      nodes.push(settings);
    }
    // The button pressed keeps the focus as the head is drawn again, Save
    // becoming Stop saving.
    const active = document.activeElement;
    const focused = active instanceof HTMLElement && this.#head.contains(active) ? active.dataset.act : undefined;
    // Two Save buttons: on one view, the head's words take a row of their own, the buttons the next.
    this.#head.classList.toggle('two-saves', this.#saves.size === 2);
    this.#head.replaceChildren(...nodes);
    if (focused) nodes.find((node) => node.dataset.act === focused)?.focus();
  }

  /**
   * FT8 and WSPR's line under the head (ft8tab.js): each mode's slot, the
   * clock's offset, or what to do while none of its frequencies lies
   * within the span; or LoRa's channels (loratab.js) or NAVTEX's
   * frequencies (navtextab.js) or ACARS's (acarstab.js), in the place of the band hopping, or the
   * pagers' FLEX messages dropped (`droppedLine`), or the weather fax's
   * station (faxtab.js);
   * hidden for the other tabs. Made again only when what it holds
   * changes, its figures moving on in place each second.
   * @param {PluginEntry | undefined} entry
   * @param {PluginState | undefined} state
   */
  #drawSlots(entry, state) {
    const line = entry?.id === FT8_ID
      ? slotsLine(state, this.#results.get(entry.id)?.messages ?? [], this.#host.capture(), Date.now() / 1000)
      : entry?.id === LORA_ID ? { slots: [], clock: null, advice: null, 
        hop: channelsLine(state, this.#host.capture(), this.#state?.holder === entry.id) }
        : entry?.id === NAVTEX_ID
          ? { slots: [], clock: null, advice: null, hop: frequenciesLine(state, this.#host.capture()) }
        : entry?.id === ACARS_ID
          ? { slots: [], clock: null, advice: null, hop: acarsChannelsLine(state, this.#host.capture()) }
        : entry?.id === FAX_ID && state?.state === 'running'
          ? { slots: [], clock: null, advice: null, hop: stationLine(this.#live.get(entry.id)?.fields ?? {}) }
        : entry?.id === PAGERS_ID
          ? { slots: [], clock: null, advice: null, hop: droppedLine(this.#results.get(entry.id)) }
          : null;
    if (!line || (!line.slots.length && !line.clock && !line.advice && !line.hop)) {
      if (!this.#slots.hidden) {
        this.#slots.hidden = true;
        this.#slots.replaceChildren();
        this.#slotsKey = '';
      }
      return;
    }
    const key = JSON.stringify([line.slots.map((slot) => slot.mode), line.clock && line.clock.warn, line.advice,
      line.hop && line.hop.warn]);
    if (key !== this.#slotsKey) {
      this.#slotsKey = key;
      const nodes = line.slots.map(() => {
        const bar = el('span', 'slot-bar');
        bar.setAttribute('aria-hidden', 'true');
        bar.append(el('i'));
        const slot = el('span', 'slot');
        slot.append(el('span'), bar, el('span'));
        return slot;
      });
      if (line.clock) nodes.push(el('span', line.clock.warn ? 'slot-clock warn' : 'slot-clock'));
      if (line.advice) nodes.push(el('span', 'warn', line.advice));
      if (line.hop) nodes.push(el('span', line.hop.warn ? 'slot-hop warn' : 'slot-hop'));
      this.#slots.replaceChildren(...nodes);
      this.#slots.hidden = false;
    }
    const nodes = this.#slots.children;
    line.slots.forEach((slot, index) => {
      const [start, bar, left] = nodes[index].children;
      if (start.textContent !== slot.text) start.textContent = slot.text;
      const width = `${Math.round(slot.share * 100)}%`;
      const fill = /** @type {HTMLElement} */ (bar.firstElementChild);
      if (fill.style.width !== width) fill.style.width = width;
      if (left.textContent !== slot.left) left.textContent = slot.left;
    });
    const clock = line.clock ? nodes[line.slots.length] : null;
    if (clock && line.clock && clock.textContent !== line.clock.text) clock.textContent = line.clock.text;
    const hop = line.hop ? nodes[nodes.length - 1] : null;
    if (hop && line.hop && hop.textContent !== line.hop.text) hop.textContent = line.hop.text;
  }

  // The DRM tab: a station's Journaline pages.

  /** The Journaline service shown, as the DRM state lists it. */
  #drmEntry() {
    return this.#drm?.journaline.find((entry) => entry.service === this.#drmService) ?? null;
  }

  /** The slideshow shown: the station's first that shows an image. */
  #drmSlideEntry() {
    return this.#drm?.slideshow.find((entry) => entry.id !== null && hasSlides(this.#drm)) ?? null;
  }

  /** What the DRM tab counts: the pages kept, and the slideshow's image. */
  #drmCount() {
    return (this.#drmEntry()?.objects ?? 0) + (this.#drmSlideEntry() ? 1 : 0);
  }

  /** What the DRM tab shows: the pages or the slideshow, as the station sends them and the switch chose. */
  #drmShows() {
    const views = drmViews(hasPages(this.#drm), hasSlides(this.#drm));
    return views.includes(this.#drmView) ? this.#drmView : views[0] ?? 'pages';
  }

  /** Ask the engine for the slideshow's image, once for each image shown. */
  #askDrmSlide() {
    const entry = this.#drmSlideEntry();
    if (!entry) return;
    const key = `${entry.service}:${entry.id}`;
    if (key === this.#drmSlideAsked || this.#drmSlide?.id === entry.id) return;
    if (this.#host.stream.askDrmSlide(entry.service)) this.#drmSlideAsked = key;
  }

  /** The page shown: the path's last, or the service's point of entry. */
  #drmPageId() {
    const entry = this.#drmEntry();
    return this.#drmPath.length ? this.#drmPath[this.#drmPath.length - 1] : entry ? entry.entry : null;
  }

  /** @param {number[]} path */
  #openDrmPath(path) {
    this.#drmPath = path;
    this.#drawHead();
    this.#drawBody();
    this.#body.scrollTop = 0;
  }

  /**
   * Ask the engine for the page shown, once for each revision of the
   * service's pages: an update of it, or a page that comes later, shows.
   */
  #askDrmPage() {
    const entry = this.#drmEntry();
    const id = this.#drmPageId();
    if (!entry || id === null) return;
    const key = `${entry.service}:${id}:${entry.revision}`;
    if (key === this.#drmAsked) return;
    if (this.#host.stream.askDrmPage(entry.service, id)) this.#drmAsked = key;
  }

  #drawDrmHead() {
    const entry = this.#drmEntry();
    const services = this.#drm?.journaline ?? [];
    const views = drmViews(hasPages(this.#drm), hasSlides(this.#drm));
    const shows = this.#drmShows(), slideshow = this.#drmSlideEntry();
    const key = JSON.stringify(['drm', shows, views, entry, slideshow?.service, slideshow && serviceName(slideshow),
      services.map(serviceName), this.#drmService, this.#drmPath.length > 1, this.#drmSlide?.url]);
    if (key === this.#keys.head) return;
    this.#keys.head = key;
    this.#saves.clear();
    this.#reading = null;
    this.#head.classList.remove('two-saves');
    const title = el('div', 'pane-title');
    /** @type {HTMLElement[]} */
    const nodes = [title];
    if (views.length > 1) {
      const group = el('div', 'drm-views');
      group.setAttribute('role', 'group');
      group.setAttribute('aria-label', 'What the DRM tab shows');
      for (const view of views) {
        const button = el('button', 'btn', view === 'pages' ? 'Pages' : 'Slideshow');
        button.type = 'button';
        button.dataset.act = 'drm-view';
        button.dataset.view = view;
        button.setAttribute('aria-pressed', String(view === shows));
        group.append(button);
      }
      nodes.push(group);
    }
    if (shows === 'slideshow') {
      title.append(el('b', '', 'Slideshow'));
      if (slideshow) title.append(el('span', 'pane-where', serviceName(slideshow)));
      if (this.#drmSlide) {
        const save = el('a', 'btn drm-save', 'Save');
        save.setAttribute('href', this.#drmSlide.url);
        save.setAttribute('download', this.#drmSlide.name);
        save.dataset.act = 'drm-save';
        save.title = 'Save the image in the Downloads folder';
        nodes.push(save);
      }
    } else {
      title.append(el('b', '', 'Journaline'));
      if (entry) title.append(el('span', 'pane-where', `${serviceName(entry)} · ${entry.objects} pages`));
    }
    if (shows === 'pages' && services.length > 1) {
      const group = el('div', 'drm-journalines');
      group.setAttribute('role', 'group');
      group.setAttribute('aria-label', 'Journaline service');
      for (const one of services) {
        const button = el('button', 'btn', serviceName(one));
        button.type = 'button';
        button.dataset.act = 'drm-service';
        button.dataset.service = String(one.service);
        button.setAttribute('aria-pressed', String(one.service === this.#drmService));
        group.append(button);
      }
      nodes.push(group);
    }
    if (shows === 'pages' && this.#drmPath.length > 1) {
      const button = backButton('Back', 'Back to the page before', 'btn');
      button.dataset.act = 'drm-back';
      nodes.push(button);
    }
    const active = document.activeElement;
    const focused = active instanceof HTMLElement && this.#head.contains(active) ? active.dataset.act : undefined;
    this.#head.replaceChildren(...nodes);
    if (focused) nodes.find((node) => node.dataset.act === focused)?.focus();
  }

  #drawDrmBody() {
    this.#leaveImages();
    if (['sat-views', 'with-map', 'with-switch'].some((one) => this.#body.classList.contains(one))) {
      this.#body.classList.remove('sat-views', 'with-map', 'with-switch');
      this.#body.replaceChildren();
      this.#keys.body = '';
    }
    if (this.#drmShows() === 'slideshow') { this.#drawDrmSlide(); return; }
    this.#askDrmPage();
    const entry = this.#drmEntry();
    const id = this.#drmPageId();
    const page = entry && id !== null ? this.#drmPages.get(`${entry.service}:${id}`) : undefined;
    const key = JSON.stringify(['drm', entry?.service, id, page]);
    if (key === this.#keys.body) return;
    this.#keys.body = key;
    const article = el('article', 'journaline');
    if (!page) {
      article.append(el('p', 'note empty', page === null
        ? 'This page has not come yet: it comes with the station\'s next round of pages.' : 'Asking for the page…'));
    } else {
      article.append(el('h3', '', page.title));
      if (page.kind === 'text' && page.body) {
        for (const paragraph of page.body.split('\n')) article.append(el('p', '', paragraph));
      } else if (page.kind === 'menu') {
        const list = el('ul', 'journaline-menu');
        for (const item of page.items) {
          const li = el('li');
          const button = el('button', item.received ? '' : 'waiting', item.text);
          button.type = 'button';
          button.dataset.drmPage = String(item.id);
          if (!item.received) button.title = 'Not come yet: it comes with the station\'s next round of pages';
          li.append(button);
          list.append(li);
        }
        article.append(list);
      } else if (page.kind === 'list') {
        const table = el('table', 'journaline-list');
        const columns = columnCount(page.rows);
        for (const row of page.rows) {
          const tr = el('tr');
          for (let n = 0; n < columns; n++) tr.append(el('td', '', row[n] ?? ''));
          table.append(tr);
        }
        article.append(table);
      }
    }
    this.#body.replaceChildren(article);
  }

  /** The slideshow's image, scaled down to the pane's width and never up. */
  #drawDrmSlide() {
    this.#askDrmSlide();
    const slide = this.#drmSlide;
    const key = JSON.stringify(['drm-slide', slide?.url]);
    if (key === this.#keys.body) return;
    this.#keys.body = key;
    const figure = el('figure', 'drm-slide');
    if (slide) {
      const image = el('img');
      image.setAttribute('src', slide.url);
      image.setAttribute('alt', 'The image that the station\'s slideshow shows');
      figure.append(image);
    } else {
      figure.append(el('p', 'note empty', 'Asking for the image…'));
    }
    this.#body.replaceChildren(figure);
  }

  /**
   * The Save buttons' sizes and titles, written only when they change.
   * @param {(import('./plugins.js').SaveButton | null)[]} saves  the journal's and the channel's I/Q's
   */
  #updateSaves(saves) {
    for (const [at, save] of saves.entries()) {
      const button = this.#saves.get(at === 0 ? 'journal' : 'channel-iq');
      if (!button || !save) continue;
      if (button.title !== save.title) button.title = save.title;
      const size = button.querySelector('.pane-save-size');
      if (size && size.textContent !== save.size) size.textContent = save.size;
    }
  }

  /**
   * How far the recording was read, written only when it changes.
   * @param {DecodedRecording} recording
   * @param {string} read  "17 of 44 s"
   */
  #updateReading(recording, read) {
    if (!this.#reading) return;
    const percent = String(recording.ended ? 100 : Math.floor(recording.read * 100));
    if (this.#reading.read.textContent !== read) this.#reading.read.textContent = read;
    const { bar } = this.#reading;
    if (bar.getAttribute('aria-valuenow') !== percent) {
      bar.setAttribute('aria-valuenow', percent);
      /** @type {HTMLElement} */ (bar.firstElementChild).style.width = `${percent}%`;
    }
  }

  /**
   * Whether a plugin has decoded its recording, to its end or an error, its results kept.
   * @param {PluginState | undefined} state
   */
  #ended(state) {
    return !!state && state.recording !== null && state.state === 'stopped';
  }

  /** @param {Event} event */
  #onHeadClick(event) {
    const target = /** @type {HTMLElement | null} */ (/** @type {Element} */ (event.target).closest('[data-act]'));
    const act = target?.dataset.act;
    if (this.#tab === null) return;
    if (this.#tab === DRM_TAB) {
      const entry = this.#drmEntry();
      if (act === 'drm-view' && target?.dataset.view) {
        this.#drmView = target.dataset.view === 'slideshow' ? 'slideshow' : 'pages';
        this.#drawHead();
        this.#drawBody();
      } else if (act === 'drm-back' && entry) this.#openDrmPath(back(this.#drmPath, entry.entry));
      else if (act === 'drm-service' && target?.dataset.service) {
        this.#drmService = Number(target.dataset.service);
        this.#openDrmPath([]);
      }
      return;
    }
    // Each by what its button showed, which the press held (#startPress) while the state may have changed: Stop on
    // a recording just read to its end would close its results.
    const pressed = target?.getAttribute('aria-pressed') === 'true';
    if (act === 'stop') {
      if (target?.dataset.ended === String(this.#ended(this.#pluginState(this.#tab)))) this.#stop(this.#tab);
    }
    else if (act === 'journal') this.#host.stream.sendPlugin(this.#tab, { journal: !pressed });
    else if (act === 'channel-iq') this.#host.stream.sendPlugin(this.#tab, { channel_iq: !pressed });
    else if (act === 'again') {
      const name = this.#pluginState(this.#tab)?.recording?.name;
      if (name) this.#host.stream.sendPlugin(this.#tab, { run: true, recording: name });
    }
    else if (act === 'settings') this.#toggleSettings(!this.#settingsOpen);
  }

  /** @param {boolean} open */
  #toggleSettings(open) {
    this.#settingsOpen = open && this.#tab !== null;
    this.#drawHead();
    this.#drawSettings();
    if (this.#settingsOpen) {
      // On a touch screen a field would bring the keyboard up over the sheet: the focus goes to its close button.
      const first = /** @type {HTMLElement | null} */ (this.#panel.querySelector(COARSE.matches
        ? '[data-close]' : 'input, select'));
      first?.focus();
    }
  }

  /** Close the settings: the focus goes back to the head's button that opened them. */
  #closeSettings() {
    this.#toggleSettings(false);
    /** @type {HTMLElement | null} */ (this.#head.querySelector('[data-act="settings"]'))?.focus();
  }

  #drawBody() {
    if (this.#pressTimer) return;     // drawn once the press ends (#endPress)
    this.#mapShown = false;
    if (this.#tab === DRM_TAB && !this.#pane.hidden) { this.#files.stop(); this.#drawDrmBody(); return; }
    const id = this.#tab;
    const entry = id === null ? undefined : this.#entry(id);
    if (!entry?.views.includes('images') || this.#pane.hidden) this.#files.stop();
    if (this.#carded !== null && (!entry || this.#pane.hidden || entry.id !== this.#card.dataset.plugin)) {
      this.#closeCard();
    }
    if (this.#card.dataset.kind === 'pass' && !this.#card.hidden && (this.#pane.hidden || id !== SATELLITES_ID)) {
      this.#closeCard();
    }
    if (!entry || this.#pane.hidden) {
      if (this.#keys.body !== '') {
        this.#keys.body = '';
        this.#body.classList.remove('with-map', 'with-images');
        this.#body.replaceChildren();
      }
      return;
    }
    const kept = this.#results.get(entry.id);
    if (entry.views.includes('images')) {
      this.#drawImages(entry, kept);
      return;
    }
    this.#leaveImages();
    const now = this.#clock(entry.id);
    if (entry.id === SATELLITES_ID) {
      this.#drawSatellites(entry, kept ? kept.entities : [], now);
      return;
    }
    if (this.#body.classList.contains('sat-views')) {
      this.#body.classList.remove('sat-views');
      this.#body.replaceChildren();
      this.#keys.body = '';
    }
    // A plugin whose entities take names: each named one's name in its first column.
    const entities = !kept ? [] : entry.names ? namedEntities(entry.id, kept.entities, this.#entityNames)
      : kept.entities;
    // What the map draws and selects: the entities, or, for NAVTEX, the stations of its messages.
    const navtex = entry.id === NAVTEX_ID;
    const placed = navtex ? navtexStations(entities) : entities;
    const acars = entry.id === ACARS_ID;
    // The ISM sensors' map comes once a sensor gives its position, ACARS's once an aircraft reports its own.
    const withMap = showsMap(entry, entities);
    this.#mapShown = withMap;
    const hasTable = withMap || entry.views.includes('table') || !entry.views.includes('journal');
    const hasJournal = entry.views.includes('journal');
    const oneView = ONE_VIEW.matches;
    // One view at a time: on one view, the map, the table or the journal; under a map, the table or the
    // journal; beside a map over the whole window, both; without a map, both one under the other.
    /** @type {View[]} */
    const choices = [];
    // A plugin whose views name its journal first, the pagers' and ACARS's: its journal or its table, a switch between
    // them, then ACARS's map on one view.
    const journalFirst = entry.views[0] === 'journal';
    if (withMap && oneView && !journalFirst) choices.push('map');
    if (withMap && !journalFirst && (oneView || (hasTable && hasJournal && !this.#full))) {
      if (hasTable) choices.push('table');
      if (hasJournal) choices.push('journal');
    }
    if (journalFirst && hasTable && !(withMap && !oneView && this.#full)) choices.push('journal', 'table');
    if (withMap && oneView && journalFirst) choices.push('map');
    const wanted = this.#shows.get(entry.id);
    const shows = wanted !== undefined && choices.includes(wanted) ? wanted : choices[0] ?? null;
    // The list under the map, hidden while the map shows alone: its table, as ever, unless its journal shows.
    const list = shows === 'map' ? (hasTable ? 'table' : 'journal') : shows;
    const showsTable = hasTable && (list === null || list === 'table');
    const showsJournal = hasJournal && (list === null || list === 'journal');
    if (this.#selected !== null && !placed.some((entity) => entity.key === this.#selected)) this.#selected = null;
    // The entities that a tap's list offers, those still there: one left is the one meant.
    this.#choices = this.#choices.filter((key) => placed.some((entity) => entity.key === key));
    if (this.#choices.length === 1) this.#selected = this.#choices.pop() ?? null;
    /** @type {(() => HTMLElement)[]} */
    const parts = [];         // the tables and the journal, made only when they are drawn again
    /** @type {unknown[]} */
    const keyParts = [entry.id, withMap, this.#selected, this.#carded, shows];
    /** @type {Map<string, string>} */
    const seen = new Map();   // each row's "Seen", which moves on in place every second
    if (showsTable) {
      // A table per group that the plugin declares, each with its own columns, or one table; LoRa's and NAVTEX's, one
      // table whose groups share their columns, a heading's row before each; ACARS's, one without groups.
      const inOne = entry.id === LORA_ID
        ? { keys: loraColumns(this.#full, oneView), cell: loraCell,
          row: (/** @type {import('./stream.js').PluginEntity} */ entity) => loraRow(entity, this.#units) }
        : navtex ? { keys: navtexColumns(oneView), cell: navtexCell, row: navtexRow }
          : acars ? { keys: acarsColumns(oneView), cell: cellText,
            row: (/** @type {import('./stream.js').PluginEntity} */ entity) => acarsRow(entity, this.#units) } : null;
      /** @type {string[][]} */
      const oneRows = [];
      /** @type {Map<string, string>} */
      const oneHeads = new Map();   // each group's name, by its first row's key
      const listed = inOne ? entities.map(inOne.row) : entities;
      // NAVTEX's and ACARS's rows that the map's selection or the card open picks out: a station's, or an aircraft's, or
      // the one whose card it is.
      const chosen = this.#carded ?? (withMap ? this.#selected : null);
      const picked = navtex ? new Set(entities.filter((entity) => (this.#carded !== null
        ? entity.key === this.#carded : stationKey(entity) === this.#selected)).map((entity) => entity.key))
        : acars ? new Set(chosen === null ? [] : [chosen]) : null;
      for (const section of tableSections(entry.groups, listed)) {
        // NAVTEX's and ACARS's latest first, until a column is chosen.
        const sorted = (navtex || acars) && this.#sort.column === null ? sortEntities(section.entities, 'seen', false)
          : sortEntities(section.entities, this.#sort.column, this.#sort.ascending);
        const rows = sorted.map((entity) => [entity.key,
          ...section.keys.map((k) => cellText(k, entity.fields[k], this.#units))]);
        for (const entity of sorted) seen.set(entity.key, (navtex ? navtexSeen : seenText)(entity.lastS, now));
        if (inOne) {
          if (sorted.length && section.name) oneHeads.set(sorted[0].key, section.name);
          oneRows.push(...sorted.map((entity) => [entity.key,
            ...inOne.keys.map((k) => inOne.cell(k, entity.fields[k]))]));
          continue;
        }
        keyParts.push(section.name, section.keys, rows);
        const press = withMap ? (hasCards(entry) ? 'both' : 'map') : hasCards(entry) ? 'card' : null;
        parts.push(() => this.#table(section.keys, rows, seen, press, section.name));
      }
      if (inOne) {
        keyParts.push(inOne.keys, oneRows, [...oneHeads], picked && [...picked]);
        parts.push(() => this.#table(inOne.keys, oneRows, seen, withMap ? 'both' : 'card', '', oneHeads, picked));
      }
      keyParts.push(this.#sort);
    }
    if (showsJournal) {
      const latest = (kept ? kept.messages : []).slice(-JOURNAL_LINES).reverse();
      const lines = (acars ? latestSent(latest) : latest)
        .map((message) => ({ ...journalLine(message, this.#units),
          ...(entry.id === LORA_ID ? lineHead(message) : navtex ? navtexHead(message, this.#entityNames)
            : acars ? this.#acarsLine(message) : {}) }));
      keyParts.push(lines);
      parts.push(() => this.#journal(lines, entry.id));
    }
    if (withMap) {
      const map = this.#pluginMap(entry);
      map.setRaster(null);
      if (entry.id === FT8_ID) map.setLegend(legendItems(entities));
      else if (entry.id === LORA_ID) map.setLegend(formatLegend(entry.groups, entities));
      const aircraft = mapAircraft(placed, this.#units);
      const tracks = this.#tracksOf(entry.id);
      keepTracks(tracks, aircraft, now, entry.trackS);
      map.setAircraft(aircraft, tracks, now);
      map.select(this.#selected);
      map.onPick = (keys) => this.#mapPicked(keys);
      const views = this.#viewSwitch(entry, choices);
      const children = !views ? [map.element, this.#resultsArea]
        : oneView ? [views, map.element, this.#resultsArea] : [map.element, views, this.#resultsArea];
      const current = this.#body.children;
      if (!this.#body.classList.contains('with-map') || current.length !== children.length
        || children.some((child, index) => current[index] !== child)) {
        this.#body.classList.remove('with-switch');
        this.#body.classList.add('with-map');
        this.#body.replaceChildren(...children);
      }
      const showsMap = !oneView || shows === 'map';
      const showsList = !oneView || shows !== 'map';
      if (map.element.hidden === showsMap) map.element.hidden = !showsMap;
      if (this.#resultsArea.hidden === showsList) this.#resultsArea.hidden = !showsList;
      for (const b of views ? views.querySelectorAll('button') : []) {
        const pressed = String(b.dataset.shows === shows);
        if (b.getAttribute('aria-pressed') !== pressed) b.setAttribute('aria-pressed', pressed);
      }
      this.#drawFoot(entry, map, placed, aircraft, oneView && showsMap, now);
    } else if (this.#body.classList.contains('with-map')) {
      this.#body.classList.remove('with-map');
      this.#body.replaceChildren();
    }
    this.#drawEntityCard(entry, entities, now);
    // Without a map, the switch heads the results, which scroll under it.
    const plainSwitch = withMap ? null : this.#viewSwitch(entry, choices);
    if (plainSwitch) {
      const current = this.#body.children;
      if (!this.#body.classList.contains('with-switch') || current.length !== 2 || current[0] !== plainSwitch
        || current[1] !== this.#resultsArea) {
        this.#body.classList.add('with-switch');
        this.#body.replaceChildren(plainSwitch, this.#resultsArea);
        this.#keys.body = '';
      }
      this.#resultsArea.hidden = false;
      for (const b of plainSwitch.querySelectorAll('button')) {
        const pressed = String(b.dataset.shows === shows);
        if (b.getAttribute('aria-pressed') !== pressed) b.setAttribute('aria-pressed', pressed);
      }
    } else if (this.#body.classList.contains('with-switch')) {
      this.#body.classList.remove('with-switch');
      this.#body.replaceChildren();
      this.#keys.body = '';
    }
    const key = JSON.stringify(keyParts);
    const scroller = withMap || plainSwitch ? this.#resultsArea : this.#body;
    if (key === this.#keys.body) {
      // The rows as they were: their "Seen" alone moves on, written only where it changed.
      for (const td of /** @type {NodeListOf<HTMLElement>} */ (scroller.querySelectorAll('td[data-seen]'))) {
        const text = seen.get(td.dataset.seen ?? '') ?? '';
        if (td.textContent !== text) td.textContent = text;
      }
      return;
    }
    this.#keys.body = key;
    const nodes = parts.map((part) => part());
    const scroll = scroller.scrollTop;
    // A Follow button pressed keeps the focus as the table is drawn again, every second.
    const active = document.activeElement;
    const focused = active instanceof HTMLElement && scroller.contains(active) ? active.dataset.follow : undefined;
    // So does a Reply, and the one whose card is open.
    const replying = active instanceof HTMLElement && scroller.contains(active) ? active.dataset.reply : undefined;
    // And a row's button, which selects its entity or opens its card.
    const picked = active instanceof HTMLElement && scroller.contains(active) && active.classList.contains('pick')
      ? active.closest('tr')?.dataset.key : undefined;
    // And a column's sort button, in the table of its group.
    const sorting = active instanceof HTMLElement && scroller.contains(active) ? active.dataset.sort : undefined;
    const sortedIn = sorting === undefined ? '' : active?.closest('table')?.querySelector('caption')?.textContent ?? '';
    const opened = this.#whyOpener?.dataset.reply;
    if (withMap || plainSwitch) this.#resultsArea.replaceChildren(...nodes);
    else this.#body.replaceChildren(...nodes);
    scroller.scrollTop = scroll;
    if (focused !== undefined) {
      /** @type {HTMLElement | null} */ (scroller.querySelector(`[data-follow="${CSS.escape(focused)}"]`))?.focus();
    }
    if (opened !== undefined) {
      const again = /** @type {HTMLElement | null} */ (scroller.querySelector(`[data-reply="${CSS.escape(opened)}"]`));
      if (again) { this.#whyOpener = again; again.setAttribute('aria-expanded', 'true'); }
      else this.#closeCard();
    }
    if (replying !== undefined) {
      /** @type {HTMLElement | null} */ (scroller.querySelector(`[data-reply="${CSS.escape(replying)}"]`))?.focus();
    }
    if (picked !== undefined) {
      /** @type {HTMLElement | null} */ (scroller.querySelector(`tr[data-key="${CSS.escape(picked)}"] .pick`))?.focus();
    }
    if (sorting !== undefined) {
      const table = [...scroller.querySelectorAll('table')]
        .find((one) => (one.querySelector('caption')?.textContent ?? '') === sortedIn);
      /** @type {HTMLElement | null} */ ((table ?? scroller).querySelector(`[data-sort="${CSS.escape(sorting)}"]`))
        ?.focus();
    }
  }

  /**
   * The satellites' table's figures and selection, written only where they changed.
   * @param {HTMLElement} table
   * @param {SatelliteRow[]} rows
   * @param {string | null} selected
   */
  #fillSatelliteTable(table, rows, selected) {
    for (const row of rows) {
      for (const tr of table.querySelectorAll(`tr[data-sat-row="${CSS.escape(row.key)}"]`)) {
        if (tr.classList.contains('picked') !== (row.key === selected)) tr.classList.toggle('picked');
        const pick = tr.querySelector('button.pick');
        const pressed = String(row.key === selected);
        if (pick && pick.getAttribute('aria-pressed') !== pressed) pick.setAttribute('aria-pressed', pressed);
        for (const td of /** @type {NodeListOf<HTMLElement>} */ (tr.querySelectorAll('td[data-cell]'))) {
          const cell = td.dataset.cell;
          if (cell === 'when') {
            if ((td.firstChild?.textContent ?? '') === row.when
              && (td.querySelector('.in')?.textContent ?? '') === row.until) continue;
            td.replaceChildren(row.when);
            if (row.until) td.append(' ', el('span', 'in', row.until));
          } else {
            const text = cell === 'highest' ? row.highest : cell === 'look' ? row.look : row.doppler;
            if (td.textContent !== text) td.textContent = text;
          }
        }
      }
    }
  }

  /**
   * The notice of a rise within five minutes, with its Follow.
   * @param {{number: number, name: string, text: string}} notice
   * @param {SatelliteRow[]} rows
   * @returns {HTMLElement}
   */
  #noticeBanner(notice, rows) {
    const banner = el('div', 'sat-notice');
    banner.setAttribute('role', 'status');
    banner.append(el('span', '', notice.text));
    const row = rows.find((one) => one.number === notice.number);
    if (row && row.follow === 'follow') banner.append(this.#followButton(row, 'notice'));
    return banner;
  }

  /**
   * The schedule's banner on the receiver shown: the minute's notice of a pass, with Skip, or the pass that holds
   * it, with Show for Meteor-M's, or Follow and Skip once its Follow stopped.
   * @param {{text: string, skip: import('./stream.js').SchedulePass | null, show: boolean, follow: boolean}} said
   * @returns {HTMLElement}
   */
  #scheduleBanner(said) {
    const banner = el('div', 'sat-notice');
    banner.setAttribute('role', 'status');
    banner.append(el('span', '', said.text));
    if (said.skip && said.follow) {
      const b = el('button', 'btn sat-follow', 'Follow');
      b.type = 'button';
      b.dataset.follow = `pass:${said.skip.number}`;
      b.setAttribute('aria-label', `Follow ${said.skip.name}`);
      banner.append(b);
    }
    if (said.skip) {
      const b = el('button', 'btn sat-follow', 'Skip');
      b.type = 'button';
      b.dataset.passSkip = `${said.skip.number}:${said.skip.riseS}`;
      b.setAttribute('aria-label', `Skip ${said.skip.name}'s pass`);
      banner.append(b);
    }
    if (said.show) {
      const b = el('button', 'btn sat-follow', 'Show');
      b.type = 'button';
      b.dataset.passShow = 'meteor';
      b.setAttribute('aria-label', "Show Meteor-M's tab");
      banner.append(b);
    }
    return banner;
  }

  /**
   * What the schedule's banner says on the receiver shown, or null.
   * @param {number} now
   * @returns {{text: string, skip: import('./stream.js').SchedulePass | null, show: boolean, follow: boolean} | null}
   */
  #scheduleSaid(now) {
    const shown = this.#shownRadio();
    const radio = this.#radios?.radios.find((one) => one.id === shown);
    const held = radio?.pass;
    if (radio && held) {
      const unfollowed = this.unfollowedPass();
      if (unfollowed) return { text: unfollowed.text, skip: unfollowed.pass, show: false, follow: unfollowed.follows };
      const imaging = scheduledPass(this.#schedule, held.number, held.riseS)?.imaging
        ?? autoOf(this.#schedule, held.number)?.imaging ?? false;
      return { text: upText(held, radio.id, imaging), skip: null, follow: false,
        show: imaging && this.#entry('meteor') !== undefined };
    }
    const pass = noticedPass(this.#schedule, shown);
    return pass ? { text: bannerText(pass, now), skip: pass, show: false, follow: false } : null;
  }

  /**
   * A satellite's Follow button: Follow, or Following, whose press stops it.
   * @param {SatelliteRow} row
   * @param {string} where  the table's or the notice's, which keep their focus apart
   * @returns {HTMLButtonElement}
   */
  #followButton(row, where) {
    const following = row.follow === 'following';
    const b = el('button', following ? 'btn sat-follow on' : 'btn sat-follow', following ? 'Following' : 'Follow');
    b.type = 'button';
    b.dataset.follow = `${where}:${row.number}`;
    b.disabled = row.follow === 'off';
    b.setAttribute('aria-label', following ? `Stop following ${row.name}` : `Follow ${row.name}`
      + (row.downlink ? ` on ${row.downlink}` : ''));
    if (b.disabled) b.title = row.followTitle;
    return b;
  }

  /**
   * A satellite's list of its downlinks, the one that Follow takes chosen.
   * @param {SatelliteRow} row
   * @returns {HTMLSelectElement}
   */
  #downlinkList(row) {
    const list = el('select', 'sat-downlink');
    list.dataset.downlink = row.key;
    list.setAttribute('aria-label', `${row.name}'s downlink, which Follow takes`);
    for (const one of row.downlinks) {
      const option = el('option', '', one.text);
      option.value = String(one.frequencyHz);
      option.selected = one.frequencyHz === row.downlinkHz;
      list.append(option);
    }
    return list;
  }

  /**
   * The satellites' table: a row per satellite, its next pass, its look and Doppler while up, the downlink
   * that Follow takes, a list where it has several, and Follow; on one view, without the look, the downlink
   * and Follow on a line of their own under the satellite's: a row of all is wider than a phone.
   * @param {SatelliteRow[]} rows
   * @param {boolean} narrow
   * @param {string | null} selected  the satellite selected, whose row stands out; a press on a row selects its own
   * @returns {HTMLElement}
   */
  #satelliteTable(rows, narrow, selected) {
    const table = el('table', 'results sat-table');
    const head = el('tr');
    const names = narrow ? ['Auto', 'Satellite', 'Next pass', 'Max', 'Doppler']
      : ['Auto', 'Satellite', 'Next pass', 'Max', 'Az El', 'Downlink', 'Doppler', ''];
    for (const name of names) {
      const th = el('th', ['Max', 'Az El', 'Doppler'].includes(name) ? 'num' : name === 'Auto' ? 'sat-auto-cell' : '',
        name);
      th.scope = 'col';
      if (!name) th.setAttribute('aria-label', 'Follow');
      head.append(th);
    }
    const thead = el('thead');
    thead.append(head);
    const body = el('tbody');
    for (const row of rows) {
      const tr = el('tr');
      tr.dataset.satRow = row.key;
      tr.classList.toggle('picked', row.key === selected);
      const when = el('td', row.up ? 'up' : '');
      when.dataset.cell = 'when';
      // The name's button selects the satellite: a press anywhere on the row does it too.
      const name = el('td');
      const pick = el('button', 'pick', row.name);
      pick.type = 'button';
      pick.dataset.sat = row.key;
      pick.setAttribute('aria-pressed', String(row.key === selected));
      pick.setAttribute('aria-label', `${row.name}: select it in the sky plot, the timeline and the map`);
      name.append(pick);
      const autoCell = el('td', 'sat-auto-cell');
      const tick = el('input');
      tick.type = 'checkbox';
      tick.checked = autoOf(this.#schedule, row.number) !== null;
      tick.disabled = this.#shownRadio() === null;
      tick.dataset.autoTick = String(row.number);
      tick.setAttribute('aria-label', `Receive ${row.name} automatically`);
      tick.title = tick.checked ? 'Received automatically: its settings are in Settings'
        : 'Receive its passes automatically on this receiver';
      autoCell.append(tick);
      tr.append(autoCell);
      const figure = (/** @type {string} */ cell) => {
        const td = el('td', 'num');
        td.dataset.cell = cell;
        return td;
      };
      tr.append(name, when, figure('highest'));
      if (!narrow) {
        const downlink = el('td');
        downlink.append(row.downlinks.length ? this.#downlinkList(row) : row.downlink);
        tr.append(figure('look'), downlink);
      }
      tr.append(figure('doppler'));
      body.append(tr);
      if (narrow) {
        tr.classList.add('sat-over');
        const under = el('tr', 'sat-under');
        under.dataset.satRow = row.key;
        const across = el('td');
        across.colSpan = names.length;
        const line = el('div', 'sat-line');
        line.append(row.downlinks.length ? this.#downlinkList(row) : el('span', '', row.downlink),
          this.#followButton(row, 'table'));
        across.append(line);
        under.append(across);
        body.append(under);
      } else {
        const cell = el('td');
        cell.append(this.#followButton(row, 'table'));
        tr.append(cell);
      }
    }
    table.append(thead, body);
    this.#fillSatelliteTable(table, rows, selected);
    if (!rows.length) {
      const wrap = el('div', 'results-wrap');
      wrap.append(table, el('p', 'note empty', 'No satellite with orbital elements yet.'));
      return wrap;
    }
    return table;
  }

  /**
   * The switch among a plugin's views, kept while they stay the same, or
   * null when they show together.
   * @param {PluginEntry} entry
   * @param {View[]} views
   * @returns {HTMLElement | null}
   */
  #viewSwitch(entry, views) {
    if (!views.length) return null;
    const key = JSON.stringify([entry.id, views]);
    if (this.#switch?.key !== key) this.#switch = { key, element: viewSwitch(entry, views) };
    return this.#switch.element;
  }

  /** The map, made once and kept, with its view, while the page lasts. */
  #mapView() {
    if (!this.#map) {
      const map = new MapView();
      map.setAntenna(this.#antenna);
      map.setSettings(this.#host.mapSettings.element);
      this.#map = map;
    }
    return this.#map;
  }

  /**
   * A press on the aircraft's or the stations' map picked these entities.
   * @param {string[]} keys
   */
  #mapPicked(keys) {
    if (keys.length > 1) {
      // Several under the finger: the foot asks which, and none is selected meanwhile.
      this.#choices = keys;
      this.#selected = null;
      this.#drawBody();
      return;
    }
    this.#pick(keys[0] ?? null);
  }

  /**
   * The satellites' tab: the notice and the table, under the sky plot or
   * the map, Sky | Map, and the timeline; the sky plot and the map side by
   * side in the whole window; on one view, Passes | Map.
   * @param {PluginEntry} entry
   * @param {import('./stream.js').PluginEntity[]} entities
   * @param {number} now
   */
  #drawSatellites(entry, entities, now) {
    const oneView = ONE_VIEW.matches;
    const state = this.#pluginState(entry.id);
    const running = state?.state === 'running';
    const rows = satelliteRows(entities, this.#host.downlinkPicks(), this.#follow, now, running);
    const selected = selectedSatellite(rows, this.#satChosen, this.#follow);
    if (this.#satChosen !== null && selected !== this.#satChosen) this.#satChosen = null;    // it left the list
    const minElevation = Number(state?.settings.min_elevation_deg ?? 0);
    const sky = this.#skyPlot();
    sky.show(skyScene(entities, selected, Number.isFinite(minElevation) ? minElevation : 0));
    const timeline = this.#passTimeline();
    const lines = timelineRows(entities, now);
    timeline.show(lines, selected, now, this.#passKinds(lines),
      this.#passOpen && !this.#card.hidden ? passId(this.#passOpen.key, this.#passOpen.pass) : null);
    const map = this.#mapView();
    map.setKind('world');
    map.setRaster(null);
    map.setNames(entry.entityNames.several);
    const { mapSettings } = this.#host;
    mapSettings.setPlugin(entry.id, entry.name, entry.trackS);
    map.setLegend([]);
    const { rings, colour, dim, labels, tracks: trackLength } = mapSettings.preferences(entry.id);
    map.setDistances(this.#units.distance, rings, colour);
    map.setDisplay(DIMMING[dim], labels, trackSeconds(trackLength, entry.trackS));
    map.setBackground(this.#backgroundOf(entry.id));
    const aircraft = mapAircraft(entities, this.#units);
    const tracks = this.#tracksOf(entry.id);
    keepTracks(tracks, aircraft, now, entry.trackS);
    map.setAircraft(aircraft, tracks);
    map.select(selected);
    const chosen = entities.find((entity) => entity.key === selected);
    map.setOrbit(groundTrack(chosen), seenCircle(chosen));
    // A press on the map selects the satellite nearest it, and elsewhere leaves the selection.
    map.onPick = (keys) => { if (keys.length) this.#satPick(keys[0]); };
    // What shows: on one view, Passes or Map; beside the spectrum, the sky plot or the map above the timeline;
    // in the whole window, both side by side.
    const full = this.#full && !oneView;
    const views = oneView ? this.#satViewSwitch([['passes', 'Passes'], ['map', 'Map']], this.#satShows)
      : full ? null : this.#satViewSwitch([['sky', 'Sky'], ['map', 'Map']], this.#satTop);
    /** @type {HTMLElement[]} */
    let children;
    if (oneView) {
      children = this.#satShows === 'map' ? [/** @type {HTMLElement} */ (views), map.element]
        : [/** @type {HTMLElement} */ (views), sky.element, timeline.element, this.#satArea];
    } else if (full) {
      if (this.#satRow.children.length !== 2 || this.#satRow.firstElementChild !== sky.element
        || this.#satRow.lastElementChild !== map.element) this.#satRow.replaceChildren(sky.element, map.element);
      children = [this.#satRow, timeline.element, this.#satArea];
    } else {
      children = [/** @type {HTMLElement} */ (views), this.#satTop === 'map' ? map.element : sky.element,
        timeline.element, this.#satArea];
    }
    if (map.element.hidden) map.element.hidden = false;
    this.#body.classList.remove('with-map', 'with-switch');
    this.#body.classList.add('sat-views');
    const current = this.#body.children;
    if (current.length !== children.length || children.some((child, index) => current[index] !== child)) {
      this.#body.replaceChildren(...children);
    }
    this.#drawSatelliteFoot(map, rows, selected, oneView && this.#satShows === 'map');
    const said = this.#scheduleSaid(now);
    // The schedule's banner takes the place of Follow's notice.
    const notice = said ? { number: said.skip?.number ?? -1, name: '', text: said.text }
      : noticeOf(entities, this.#follow, now);
    const autos = this.#schedule.auto.map((one) => one.number);
    // The look and the downlink only where the pane is wide enough for them, as on one view.
    const narrow = oneView || this.#body.clientWidth < SATELLITES_WIDE_PX;
    const buttons = said && [said.skip?.riseS, said.show, said.follow];
    const key = JSON.stringify([entry.id, rows, notice, this.#followNote, narrow, selected, autos, buttons,
      this.#shownRadio()]);
    if (key === this.#keys.body) return;
    this.#keys.body = key;
    // While the rows, their downlinks and Follow's buttons stay, the figures, the selection and the notice's text
    // change in place, every second: a downlink's list that is open stays open.
    const shape = JSON.stringify([entry.id, rows.map((row) => [row.key, row.name, row.up, row.downlink,
      row.downlinkHz, row.downlinks, row.follow]), notice?.number, this.#followNote, narrow, autos, buttons,
      this.#shownRadio()]);
    const table = this.#satArea.querySelector('table');
    if (shape === this.#satShape && table) {
      this.#fillSatelliteTable(table, rows, selected);
      const text = this.#satArea.querySelector('.sat-notice > span');
      if (notice && text && text.textContent !== notice.text) text.textContent = notice.text;
      return;
    }
    this.#satShape = shape;
    const nodes = [];
    if (this.#followNote) nodes.push(el('p', 'note sat-refused', this.#followNote));
    if (said) nodes.push(this.#scheduleBanner(said));
    else if (notice) nodes.push(this.#noticeBanner(notice, rows));
    nodes.push(this.#satelliteTable(rows, narrow, selected));
    const scroll = this.#satArea.scrollTop;
    // A Follow button or a satellite's name pressed keeps the focus as the table is drawn again, every second.
    const active = document.activeElement;
    const focused = active instanceof HTMLElement && this.#satArea.contains(active)
      ? (active.dataset.follow ? `[data-follow="${CSS.escape(active.dataset.follow)}"]`
        : active.dataset.autoTick ? `input[data-auto-tick="${CSS.escape(active.dataset.autoTick)}"]`
        : active.dataset.passSkip ? `[data-pass-skip="${CSS.escape(active.dataset.passSkip)}"]`
        : active.dataset.sat ? `button[data-sat="${CSS.escape(active.dataset.sat)}"]`
          : active.dataset.downlink ? `select[data-downlink="${CSS.escape(active.dataset.downlink)}"]` : null) : null;
    this.#satArea.replaceChildren(...nodes);
    this.#satArea.scrollTop = scroll;
    if (focused) /** @type {HTMLElement | null} */ (this.#satArea.querySelector(focused))?.focus();
  }

  /**
   * Each pass's kind on the timeline, by passId, once a satellite is received automatically; null otherwise.
   * @param {import('./satelliteviews.js').TimelineRow[]} lines
   * @returns {Map<string, import('./schedule.js').PassKind> | null}
   */
  #passKinds(lines) {
    if (!this.#schedule.auto.length) return null;
    /** @type {Map<string, import('./schedule.js').PassKind>} */
    const kinds = new Map();
    for (const line of lines) {
      for (const pass of line.passes) {
        const kind = passKind(scheduledPass(this.#schedule, Number(line.key), pass.riseS ?? pass.highestS));
        if (kind !== 'other') kinds.set(passId(line.key, pass), kind);
      }
    }
    return kinds;
  }

  /**
   * A press on a pass of the timeline: its card under the timeline, where the press landed; on one view, a sheet.
   * @param {string} key
   * @param {import('./satelliteviews.js').SatellitePass} pass
   * @param {number} x  across the timeline, px
   */
  #openPassCard(key, pass, x) {
    if (!this.#card.hidden) this.#closeCard();
    this.#passOpen = { key, pass };
    const timeline = this.#passTimeline().element;
    this.#openCard(timeline, SATELLITES_ID, 'pass', this.#passCardBody(), x);
    this.#drawBody();
  }

  /** The open pass's card, if any, drawn again as the schedule changes, its focus kept. */
  #drawPassCard() {
    if (this.#pressTimer) return;     // drawn once the press ends (#endPress)
    if (this.#card.hidden || this.#card.dataset.kind !== 'pass') return;
    const before = document.activeElement instanceof HTMLElement && this.#card.contains(document.activeElement)
      ? document.activeElement.dataset.act : undefined;
    const body = this.#passCardBody();
    const heading = body.querySelector('h3');
    if (heading) heading.id = 'plugin-card-heading';
    this.#card.replaceChildren(body);
    // Longer words may have made it taller: it stays within the window.
    const lowest = window.innerHeight - 8 - this.#card.offsetHeight;
    if (!ONE_VIEW.matches && this.#card.offsetTop > lowest) {
      this.#card.style.top = `${Math.round(Math.max(8, lowest))}px`;
    }
    if (before) /** @type {HTMLElement | null} */ (this.#card.querySelector(`[data-act="${before}"]`))?.focus();
  }

  /**
   * The open pass's card: its times, highest elevation and directions, what will happen, Close and Skip or Schedule.
   * @returns {HTMLElement}
   */
  #passCardBody() {
    const open = /** @type {{key: string, pass: import('./satelliteviews.js').SatellitePass}} */ (this.#passOpen);
    const number = Number(open.key);
    const kept = this.#results.get(SATELLITES_ID);
    const entity = kept?.entities.find((one) => one.key === open.key);
    const name = typeof entity?.fields.name === 'string' ? entity.fields.name : open.key;
    const scheduled = scheduledPass(this.#schedule, number, open.pass.riseS ?? open.pass.highestS);
    const card = passCard(name, open.pass, autoOf(this.#schedule, number), scheduled, Date.now() / 1000);
    const body = el('div', 'plugin-card-body pass-card');
    body.append(el('h3', '', card.title), el('p', 'pass-when', card.when), el('p', 'pass-words', card.words));
    const actions = el('div', 'actions');
    const close = el('button', 'btn', 'Close');
    close.type = 'button';
    close.dataset.act = 'close';
    actions.append(close);
    if (card.action) {
      const skip = card.action === 'skip';
      const b = el('button', skip ? 'btn' : 'btn primary', skip ? (ONE_VIEW.matches ? 'Skip this pass' : 'Skip')
        : 'Schedule');
      b.type = 'button';
      b.dataset.act = skip ? 'pass-skip' : 'pass-schedule';
      actions.append(b);
    }
    body.append(actions);
    return body;
  }

  /** The sky plot, made once and kept. */
  #skyPlot() {
    if (!this.#sky) {
      this.#sky = new SkyPlot();
      this.#sky.onPick = (key) => this.#satPick(key);
    }
    return this.#sky;
  }

  /** The timeline, made once and kept. */
  #passTimeline() {
    if (!this.#timeline) {
      this.#timeline = new PassTimeline();
      this.#timeline.onPick = (key) => this.#satPick(key);
      this.#timeline.onPass = (key, pass, x) => this.#openPassCard(key, pass, x);
    }
    return this.#timeline;
  }

  /**
   * Select a satellite, in every view of the tab.
   * @param {string} key
   */
  #satPick(key) {
    this.#satChosen = key;
    this.#satFootClosed = false;
    this.#drawBody();
  }

  /**
   * The satellites' switch between two views, kept while they stay the same.
   * @param {[string, string][]} views  each view's value and name
   * @param {string} shown
   * @returns {HTMLElement}
   */
  #satViewSwitch(views, shown) {
    const key = JSON.stringify(views);
    if (this.#satSwitch?.key !== key) {
      const group = el('div', 'segmented map-switch');
      group.setAttribute('role', 'group');
      group.setAttribute('aria-label', 'Show');
      for (const [value, name] of views) {
        const b = el('button', '', name);
        b.type = 'button';
        b.dataset.satView = value;
        group.append(b);
      }
      this.#satSwitch = { key, element: group };
    }
    for (const b of this.#satSwitch.element.querySelectorAll('button')) {
      const pressed = String(b.dataset.satView === shown);
      if (b.getAttribute('aria-pressed') !== pressed) b.setAttribute('aria-pressed', pressed);
    }
    return this.#satSwitch.element;
  }

  /**
   * On one view while the map shows, the selected satellite's figures at
   * the map's foot, which its close button closes until another is
   * selected.
   * @param {MapView} map
   * @param {SatelliteRow[]} rows
   * @param {string | null} selected
   * @param {boolean} shows
   */
  #drawSatelliteFoot(map, rows, selected, shows) {
    const row = shows && !this.#satFootClosed ? rows.find((one) => one.key === selected) : undefined;
    const details = row ? [['Next pass', [row.when, row.until].filter(Boolean).join(' ')], ['Max', row.highest],
      ['Az El', row.look], ['Downlink', row.downlink], ['Doppler', row.doppler]].filter(([, value]) => value) : null;
    const text = JSON.stringify(row ? [row.name, details] : null);
    if (text === this.#keys.foot) return;
    const before = this.#keys.foot;
    this.#keys.foot = text;
    const foot = map.foot;
    if (!row || !details) {
      foot.hidden = true;
      foot.replaceChildren();
      return;
    }
    if (!before || JSON.parse(before)?.[0] !== row.name) {
      const head = el('div', 'map-foot-head');
      const close = closeButton('Close the details');
      close.dataset.satFootClose = '';
      head.append(el('h3', '', row.name), close);
      foot.replaceChildren(head);
      foot.setAttribute('role', 'group');
      foot.setAttribute('aria-label', `${row.name}'s details`);
    }
    const list = el('dl', 'map-details pinned-scroll');
    for (const [name, value] of details) {
      const item = el('div');
      item.append(el('dt', '', name), el('dd', '', value));
      list.append(item);
    }
    // The list scrolls under the head, and keeps where it was scrolled to as it is drawn again.
    const head = /** @type {HTMLElement} */ (foot.firstElementChild);
    const scroll = head.nextElementSibling?.scrollTop ?? 0;
    head.nextElementSibling?.remove();
    head.after(list);
    list.scrollTop = scroll;
    foot.hidden = false;
  }

  /**
   * Select an entity, or none, on the map and in the table, whose row comes into view.
   * @param {string | null} key
   */
  #pick(key) {
    this.#choices = [];
    this.#selected = key;
    this.#drawBody();
    if (key !== null) {
      // NAVTEX's station picks out its messages, the first of which comes into view.
      const row = /** @type {HTMLElement | null} */ (this.#resultsArea.querySelector(
        this.#tab === NAVTEX_ID ? 'tr.picked' : `tr[data-key="${CSS.escape(key)}"]`));
      if (!this.#resultsArea.hidden) row?.scrollIntoView({ block: 'nearest' });
    }
  }

  /**
   * The map's foot: the list that asks which entity a finger meant, or, on
   * one view while the map shows, the selected one's details; its close
   * button or a press on the map elsewhere closes either.
   * @param {PluginEntry} entry
   * @param {MapView} map
   * @param {import('./stream.js').PluginEntity[]} entities  what the map draws, NAVTEX's stations
   * @param {import('./mapview.js').MapAircraft[]} aircraft  those on the map
   * @param {boolean} details  the selected one's details show there
   * @param {number} now
   */
  #drawFoot(entry, map, entities, aircraft, details, now) {
    const navtex = entry.id === NAVTEX_ID;
    const selected = details && this.#selected !== null
      ? entities.find((entity) => entity.key === this.#selected) : undefined;
    /** @type {{title: string, close: string, choices: string[][],
     *   details: {name: string, value: string, long?: boolean}[]} | null} */
    let shown = null;
    if (this.#choices.length) {
      shown = { title: `Which ${navtex ? 'station' : entry.entityNames.one}?`, close: 'Close the list', details: [],
        choices: this.#choices.map((k) => {
        const one = aircraft.find((a) => a.key === k);
        return [k, one ? one.label : k, one ? one.detail : ''];
      }) };
    } else if (selected) {
      const name = entityName(selected);
      shown = { title: name, close: 'Close the details', choices: [],
        details: entry.id === ACARS_ID ? acarsFlight(selected, this.#units)
          : entityDetails(selected, navtex ? STATION_KEYS
            : tableColumns(entry.groups, entities).filter((key) => key !== GROUP_FIELD), now, this.#units) };
    }
    const text = JSON.stringify(shown);
    if (text === this.#keys.foot) return;
    const before = /** @type {typeof shown} */ (this.#keys.foot ? JSON.parse(this.#keys.foot) : null);
    this.#keys.foot = text;
    const foot = map.foot;
    if (!shown) {
      foot.hidden = true;
      foot.replaceChildren();
      return;
    }
    // The head, and its close button with the focus that it may have, stay while their words do: "Seen" moves every
    // second.
    const label = shown.choices.length ? shown.title : `${shown.title}'s details`;
    if (!before || before.title !== shown.title || before.close !== shown.close
      || before.choices.length > 0 !== shown.choices.length > 0) {
      const head = el('div', 'map-foot-head');
      const close = closeButton(shown.close);
      close.dataset.footClose = '';
      head.append(el('h3', '', shown.title), close);
      foot.replaceChildren(head);
      foot.setAttribute('role', 'group');
      foot.setAttribute('aria-label', label);
    }
    const focused = /** @type {HTMLElement | null} */ (foot.querySelector('[data-choose]:focus'));
    /** @type {HTMLElement} */
    let list;
    if (shown.choices.length) {
      list = el('ul', 'map-choices pinned-scroll');
      for (const [k, name, detail] of shown.choices) {
        const item = el('li');
        const b = el('button');
        b.type = 'button';
        b.dataset.choose = k;
        b.append(el('span', '', name));
        if (detail) b.append(el('span', 'detail', detail));
        item.append(b);
        list.append(item);
      }
    } else {
      list = el('dl', 'map-details pinned-scroll');
      for (const { name, value, long } of shown.details) {
        const item = el('div', long ? 'long' : '');
        item.append(el('dt', '', name), el('dd', '', value));
        list.append(item);
      }
    }
    // The list scrolls under the head, and keeps where it was scrolled to as it is drawn again.
    const head = /** @type {HTMLElement} */ (foot.firstElementChild);
    const scroll = head.nextElementSibling?.scrollTop ?? 0;
    head.nextElementSibling?.remove();
    head.after(list);
    list.scrollTop = scroll;
    if (focused?.dataset.choose) {
      /** @type {HTMLElement | null} */ (list.querySelector(`[data-choose="${CSS.escape(focused.dataset.choose)}"]`))
        ?.focus();
    }
    foot.hidden = false;
  }

  /**
   * @param {string[]} keys
   * @param {string[][]} rows  each entity's key and its cells
   * @param {Map<string, string>} seen  when each was last seen, by its key, a cell that moves on in place
   * @param {'map' | 'card' | 'both' | null} press  what a press on a row does: select its entity, on the map too,
   *   open its card, with its name, or both, for the ISM sensors' map; nothing for null
   * @param {string} heading  its group's, "" for a table in one piece
   * @param {Map<string, string>} [groups]  a heading's row before the row of each key, LoRa's formats or NAVTEX's
   * @param {Set<string> | null} [picked]  the keys of the rows picked out, where not the one selected: NAVTEX's
   * @returns {HTMLElement}
   */
  #table(keys, rows, seen, press, heading, groups, picked = null) {
    const table = el('table', 'results');
    if (heading) table.createCaption().textContent = heading;
    const head = el('tr');
    // Seen after the keys, or before a column that comes after it, FT8 and WSPR's message (`seenAt`).
    const at = seenAt(keys);
    for (const column of [...keys.slice(0, at), 'seen', ...keys.slice(at)]) {
      const th = el('th', isLongText(column, keys) ? 'long' : '');
      th.scope = 'col';
      const sorted = this.#sort.column === column;
      th.setAttribute('aria-sort', sorted ? (this.#sort.ascending ? 'ascending' : 'descending') : 'none');
      const b = el('button', 'sort', column === 'seen' ? 'Seen' : columnName(column));
      b.type = 'button';
      b.dataset.sort = column;
      if (sorted) b.append(sortArrow(this.#sort.ascending));
      th.append(b);
      head.append(th);
    }
    const thead = el('thead');
    thead.append(head);
    const body = el('tbody');
    for (const [key, ...cells] of rows) {
      const group = groups?.get(key);
      if (group !== undefined) {
        const row = el('tr', 'group');
        const th = el('th', '', group);
        th.scope = 'colgroup';
        th.colSpan = keys.length + 1;
        row.append(th);
        body.append(row);
      }
      const tr = el('tr');
      const when = el('td', '', seen.get(key) ?? '');
      when.dataset.seen = key;
      cells.forEach((cell, index) => {
        if (index === at) tr.append(when);
        if (press && index === 0) {
          // The first cell's button selects the row's entity, or opens its card: a press anywhere on the row
          // does it too.
          const td = el('td', groups ? 'who' : '');
          const pick = el('button', 'pick', cell);
          pick.type = 'button';
          // A row without a first cell's value, such as an aircraft without its call sign yet, is named by its key.
          const named = cell === '—' ? key : cell;
          const details = groups && !picked ? 'its details' : 'its details and name';
          const pressed = String(picked ? picked.has(key) : key === this.#selected);
          if (press === 'map') {
            pick.setAttribute('aria-pressed', pressed);
            pick.setAttribute('aria-label', `${named}: select and centre the map on it`);
          } else if (press === 'both') {
            pick.setAttribute('aria-pressed', pressed);
            pick.setAttribute('aria-haspopup', 'dialog');
            pick.setAttribute('aria-expanded', String(key === this.#carded));
            pick.setAttribute('aria-label', `${named}: select it on the map, ${details}`);
          } else {
            pick.setAttribute('aria-haspopup', 'dialog');
            pick.setAttribute('aria-expanded', String(key === this.#carded));
            pick.setAttribute('aria-label', `${named}: ${details}`);
          }
          td.append(pick);
          tr.append(td);
        } else {
          tr.append(el('td', groups && keys[index] === 'latest' ? 'latest'
            : isLongText(keys[index], keys) ? 'long' : '', cell));
        }
      });
      if (at >= cells.length) tr.append(when);
      if (press) {
        tr.dataset.key = key;
        tr.classList.toggle('picked', picked ? picked.has(key)
          : key === (press === 'card' ? this.#carded : this.#selected));
      }
      body.append(tr);
    }
    table.append(thead, body);
    if (!rows.length) {
      const wrap = el('div', 'results-wrap');
      wrap.append(table, el('p', 'note empty', 'Nothing decoded yet.'));
      return wrap;
    }
    return table;
  }

  /**
   * An ACARS message for the journal, its time when it was sent.
   * @param {import('./stream.js').PluginMessage} message
   * @returns {{time: string, acars: import('./acarstab.js').AcarsLine}}
   */
  #acarsLine(message) {
    const acars = acarsLine(message, this.#entityNames, this.#units);
    return { time: journalLine({ ...message, timeS: acars.timeS }).time, acars };
  }

  /**
   * An ACARS message's item: who sent it and its type, what a report of a
   * flight's times or its position says, what a controller or a pilot says,
   * a phrase a line, and what it answers, then its text line for line; one
   * without a text dimmed, on one line.
   * @param {string} time
   * @param {import('./acarstab.js').AcarsLine} line
   * @returns {HTMLElement}
   */
  #acarsItem(time, line) {
    const item = el('li', line.parts.length ? 'acars' : 'acars bare');
    const body = el('div');
    const head = el('p');
    if (line.to) head.append(el('span', 'to', 'To'), ' ');
    head.append(el('b', 'who', line.who));
    if (line.flight) head.append(' ', el('span', 'flight', line.flight));
    if (line.kind) head.append(' ', el('span', 'kind', line.kind));
    body.append(head);
    if (line.says) body.append(el('p', 'says', line.says));
    for (const { text, urgent } of line.phrases) {
      const says = el('p', 'says');
      says.append(urgent ? el('mark', '', text) : text);
      body.append(says);
    }
    if (line.answers) body.append(el('p', 'answers', `Answers: ${line.answers}`));
    if (line.parts.length) {
      const text = el('pre');
      text.append(...line.parts.map((part) => (part.missing ? el('mark', '', part.text) : part.text)));
      body.append(text);
    }
    item.append(el('time', '', time), body);
    return item;
  }

  /**
   * @param {(import('./plugins.js').JournalLine & {format?: string, who?: string,
   *   acars?: import('./acarstab.js').AcarsLine})[]} lines  the latest first, LoRa's with their format, NAVTEX's with
   *   their frequency, and sender, ACARS's in parts
   * @param {string} id  the plugin's
   * @returns {HTMLElement}
   */
  #journal(lines, id) {
    const list = el('ol', 'journal');
    list.setAttribute('aria-label', 'Messages, the latest first');
    for (const line of lines) {
      if (line.acars) {
        list.append(this.#acarsItem(line.time, line.acars));
        continue;
      }
      const item = el('li');
      const says = el('span', '', line.text);
      // The frame as its standard format writes it, under what it says.
      if (line.frame) says.append(el('code', 'frame', line.frame));
      item.append(el('time', '', line.time));
      if (line.format) item.append(el('span', 'format', line.format));
      if (line.who) item.append(el('b', 'who', line.who));
      item.append(says);
      // A message's Reply, greyed: Radiolack does not transmit, and Why?'s card says so.
      if (line.reply) {
        const reply = el('button', 'reply', 'Reply');
        reply.type = 'button';
        reply.dataset.reply = String(line.sequence);
        reply.dataset.why = '';
        reply.dataset.plugin = id;
        reply.setAttribute('aria-label', `Reply to ${line.reply}`);
        reply.setAttribute('aria-haspopup', 'dialog');
        reply.setAttribute('aria-expanded', 'false');
        reply.title = 'Why transmission is off';
        item.append(reply);
      }
      list.append(item);
    }
    if (!lines.length) list.append(el('li', 'note empty', 'No message yet.'));
    return list;
  }

  /**
   * A satellite's downlink chosen in its list: kept for its next Follow, and taken at once by the Follow under way,
   * its offset back to zero.
   * @param {Event} event
   */
  #onBodyChange(event) {
    const list = event.target;
    if (!(list instanceof HTMLSelectElement) || list.dataset.downlink === undefined) return;
    const number = Number(list.dataset.downlink), hz = Number(list.value);
    const kept = this.#results.get(SATELLITES_ID);
    const row = satelliteRows(kept ? kept.entities : [], this.#host.downlinkPicks(), this.#follow, Date.now() / 1000)
      .find((one) => one.number === number);
    if (!row || !row.downlinks.some((one) => one.frequencyHz === hz)) return;
    this.#host.pickDownlink(number, hz === row.downlinks[0].frequencyHz ? null : hz);
    if (row.follow === 'following' && hz !== row.downlinkHz) this.#host.stream.follow(number, hz);
    this.#drawBody();
  }

  /** @param {Event} event */
  #onBodyClick(event) {
    const target = /** @type {Element} */ (event.target);
    const link = /** @type {HTMLElement | null} */ (target.closest('[data-drm-page]'));
    if (link) {
      const entry = this.#drmEntry();
      const path = this.#drmPath.length || !entry ? this.#drmPath : [entry.entry];
      this.#openDrmPath(followLink(path, Number(link.dataset.drmPage)));
      return;
    }
    const reply = /** @type {HTMLElement | null} */ (target.closest('[data-reply]'));
    if (reply) { this.#toggleWhy(reply); return; }
    const tick = /** @type {HTMLInputElement | null} */ (target.closest('input[data-auto-tick]'));
    if (tick) {
      // Ticked on the receiver shown; the box shows the schedule once it comes back.
      const shown = this.#shownRadio();
      if (shown !== null) this.#host.stream.schedule(autoCommand(Number(tick.dataset.autoTick), tick.checked, shown));
      return;
    }
    const skip = /** @type {HTMLElement | null} */ (target.closest('[data-pass-skip]'))?.dataset.passSkip;
    if (skip) {
      const [number, riseS] = skip.split(':').map(Number);
      const pass = this.#schedule.passes.find((one) => one.number === number && one.riseS === riseS);
      if (pass) this.skipPass(pass);
      return;
    }
    if (target.closest('[data-pass-show]')) {
      this.#showPlugin('meteor');
      return;
    }
    const follow = /** @type {HTMLButtonElement | null} */ (target.closest('[data-follow]'));
    if (follow) {
      const [where, id] = (follow.dataset.follow ?? '').split(':');
      const number = Number(id);
      if (where === 'pass') {
        this.#host.stream.follow(number, null);     // on the pass's downlink
        return;
      }
      const kept = this.#results.get(SATELLITES_ID);
      const rows = satelliteRows(kept ? kept.entities : [], this.#host.downlinkPicks(), this.#follow,
        Date.now() / 1000);
      const row = rows.find((one) => one.number === number);
      // Follow began or ended under the press: the button showed the other.
      if (!row || (row.follow === 'following') !== follow.classList.contains('on')) return;
      if (row.follow === 'following') this.#host.stream.stopFollow();
      else this.#host.stream.follow(number, row.downlinkHz);
      return;
    }
    const satView = /** @type {HTMLElement | null} */ (target.closest('[data-sat-view]'))?.dataset.satView;
    if (satView === 'sky' || satView === 'map' && !ONE_VIEW.matches) {
      this.#satTop = satView;
      this.#drawBody();
      return;
    }
    if (satView === 'passes' || satView === 'map') {
      this.#satShows = satView;
      this.#drawBody();
      return;
    }
    if (target.closest('[data-sat-foot-close]')) {
      this.#satFootClosed = true;
      this.#drawBody();
      this.#map?.element.focus();
      return;
    }
    const satRow = /** @type {HTMLElement | null} */ (target.closest('tr[data-sat-row]'));
    if (satRow && satRow.dataset.satRow) {
      this.#satPick(satRow.dataset.satRow);
      if (target.closest('.pick')) {
        /** @type {HTMLElement | null} */ (this.#satArea.querySelector(
          `button[data-sat="${CSS.escape(satRow.dataset.satRow)}"]`))?.focus();
      }
      return;
    }
    const shows = /** @type {HTMLElement | null} */ (target.closest('[data-shows]'))?.dataset.shows;
    if (this.#tab !== null && (shows === 'map' || shows === 'table' || shows === 'journal')) {
      this.#shows.set(this.#tab, shows);
      this.#drawBody();
      return;
    }
    const chosen = /** @type {HTMLElement | null} */ (target.closest('[data-choose]'))?.dataset.choose;
    if (chosen !== undefined && this.#map) {
      this.#pick(chosen);
      // The list went: the focus goes to the details' close button on one view, or else to the map.
      (this.#map.foot.querySelector('button') ?? this.#map.element).focus();
      return;
    }
    if (target.closest('[data-foot-close]') && this.#map) {
      this.#pick(null);
      this.#map.element.focus();
      return;
    }
    const row = /** @type {HTMLElement | null} */ (target.closest('tr[data-key]'));
    const shown = this.#tab === null ? undefined : this.#entry(this.#tab);
    if (row && row.dataset.key && shown && hasCards(shown) && !this.#mapShown) {
      const opener = row.querySelector('.pick');
      if (opener instanceof HTMLElement) this.#openEntityCard(shown, row.dataset.key, opener);
      return;
    }
    if (row && row.dataset.key && shown && hasCards(shown) && this.#map) {
      // The ISM sensors' map, or LoRa's: the row's sensor selected on it, and its card open; on one view,
      // the card a sheet over the table, the map showing it once chosen.
      const key = row.dataset.key;
      this.#choices = [];
      const message = shown.id === NAVTEX_ID
        ? this.#results.get(shown.id)?.entities.find((entity) => entity.key === key) : undefined;
      this.#selected = message ? stationKey(message) : key;
      this.#drawBody();
      this.#map.centreOn(this.#selected);
      const opener = this.#resultsArea.querySelector(`tr[data-key="${CSS.escape(key)}"] .pick`);
      if (opener instanceof HTMLElement) this.#openEntityCard(shown, key, opener);
      return;
    }
    if (row && row.dataset.key && shown && this.#map) {
      const key = row.dataset.key;
      this.#choices = [];
      this.#selected = key;
      // On one view the map comes, with its details at the foot, then centres on it above them.
      const toMap = ONE_VIEW.matches && this.#shows.get(shown.id) !== 'map';
      if (toMap) this.#shows.set(shown.id, 'map');
      this.#drawBody();
      this.#map.centreOn(key);
      if (toMap) {
        if (target.closest('.pick')) this.#map.foot.querySelector('button')?.focus();
        return;
      }
      // The table was drawn again: the focus goes back to the row's button.
      const pick = /** @type {HTMLElement | null} */ (this.#resultsArea.querySelector(
        `tr[data-key="${CSS.escape(key)}"] .pick`));
      if (target.closest('.pick')) pick?.focus();
      return;
    }
    const b = /** @type {HTMLElement | null} */ (target.closest('[data-sort]'));
    if (!b || !b.dataset.sort) return;
    const column = b.dataset.sort;
    this.#sort = this.#sort.column === column ? { column, ascending: !this.#sort.ascending }
      : { column, ascending: column !== 'seen' };
    this.#drawBody();
  }

  #drawSettings() {
    if (this.#pressTimer) return;     // drawn once the press ends (#endPress)
    // The settings open stay, with what is typed in the keys' form, until the plugins' state tells of them.
    if (this.#reopening && this.#settingsOpen) return;
    const id = this.#tab;
    const entry = id === null ? undefined : this.#entry(id);
    const state = id === null ? undefined : this.#pluginState(id);
    const open = this.#settingsOpen && !!entry && !!state && !this.#pane.hidden;
    const sheet = open && ONE_VIEW.matches;
    this.#paneScrim.hidden = !sheet;      // a sheet: the results behind it take no press
    if ((this.#panel.getAttribute('aria-modal') === 'true') !== sheet) {
      if (sheet) this.#panel.setAttribute('aria-modal', 'true');
      else this.#panel.removeAttribute('aria-modal');
    }
    const remote = this.#host.stream.remote;
    const key = open && entry && state
      ? JSON.stringify([entry.id, state.settings, state.fromPlan, state.outputs, state.refused, remote,
        state.reservation?.offered]) : '';
    if (this.#panel.hidden === !open && key === this.#keys.settings) { this.#settingsSkipped = false; return; }
    // A text field being typed in keeps its text while another interface changes a setting: the panel is drawn
    // again once the focus leaves it (the panel's focusout). A box or a list follows at once, and keeps the focus.
    const focused = /** @type {HTMLElement | null} */ (this.#panel.querySelector(':focus'));
    const typing = focused instanceof HTMLInputElement && (focused.type === 'text' || focused.type === 'password')
      && (!!focused.dataset.setting || !!focused.dataset.port || !!focused.closest('.sat-settings, .lora-keys'));
    if (open && !this.#panel.hidden && typing
      && entry?.id === this.#panel.querySelector('[data-plugin]')?.getAttribute('data-plugin')) {
      this.#settingsSkipped = true;
      return;
    }
    this.#settingsSkipped = false;
    this.#keys.settings = key;
    this.#panel.hidden = !open;
    // Why?'s card goes with the settings it explains.
    if (this.#card.dataset.kind === 'why' && this.#whyOpener?.dataset.reply === undefined
      && (!open || this.#card.dataset.plugin !== entry?.id)) this.#closeCard();
    // The keys' form goes with the settings, and what was typed in it.
    if (!open || !entry?.keys) this.#loraKeys.close();
    if (!open || !entry || !state) { this.#panel.replaceChildren(); return; }
    const head = el('div', 'pane-settings-head');
    head.append(el('h3', '', `${possessive(entry.name)} settings`));
    const close = closeButton('Close the settings');
    close.dataset.close = '';
    head.append(close);
    // The head stays in sight, with its close button, while the settings scroll under it.
    const form = el('div', 'pane-settings-body pinned-scroll');
    form.dataset.plugin = entry.id;
    // The settings that share a group's heading go together under it, as the ISM sensors' protocols.
    /** @type {HTMLElement} */
    let into = form;
    for (const setting of entry.settings) {
      // A box that the band plan in use leaves without a use, as an ACARS channel that it does not name.
      if (setting.type === 'bool' && state.reservation?.offered[setting.key]?.length === 0) continue;
      if (setting.group && (into === form || into.dataset.group !== setting.group)) {
        into = el('fieldset', 'setting-group');
        into.dataset.group = setting.group;
        into.append(el('legend', '', setting.group));
        // A line under the heading, such as the ISM sensors' privacy line beside their tyres' boxes.
        const note = entry.notes.find((n) => n.group === setting.group);
        if (note) into.append(el('p', 'note', note.text));
        form.append(into);
      } else if (!setting.group) into = form;
      const value = state.settings[setting.key] ?? setting.default;
      const inputId = `ps-${entry.id}-${setting.key}`;
      if (setting.type === 'text' && setting.key === DESCRIBED_KEY) {
        // A text that its plugin checks shows as a form of its own: the ISM sensors' described protocols.
        into.append(...this.#describedPart(value));
        continue;
      }
      if (setting.type === 'bool') {
        const label = el('label', 'check');
        const box = el('input');
        box.type = 'checkbox';
        box.id = inputId;
        box.checked = value === true;
        box.dataset.setting = setting.key;
        label.append(box, ` ${setting.name}`);
        if (entry.id === ACARS_ID) {
          // Its channels' boxes, up to thirteen under a heading, in two columns.
          const columns = into.querySelector('.box-columns') ?? into.appendChild(el('div', 'box-columns'));
          columns.append(label);
        } else into.append(label);
        continue;
      }
      const field = el('div', 'field');
      const label = el('label', '', isFrequency(setting) ? `${setting.name} (MHz)` : setting.name);
      label.htmlFor = inputId;
      field.append(label);
      if (setting.type === 'choice') {
        const select = el('select');
        select.id = inputId;
        select.dataset.setting = setting.key;
        // Those that the band plan in use leaves, LoRa's bands, and the one chosen, which another plan may not have.
        const offered = state.reservation?.offered[setting.key];
        // The weather fax's stations, each its frequencies under its name.
        const groups = entry.id === FAX_ID && setting.key === STATION_KEY ? stationGroups(setting.options)
          : [{ station: null, options: setting.options }];
        for (const group of groups) {
          const into = group.station === null ? select : el('optgroup');
          if (into !== select) {
            into.setAttribute('label', String(group.station));
            select.append(into);
          }
          for (const option of group.options) {
            if (offered && option.value !== value && !offered.includes(option.value)) continue;
            const o = el('option', '', option.name);
            o.value = option.value;
            o.selected = option.value === value;
            into.append(o);
          }
        }
        field.append(select);
      } else {
        // A number, or a text that its plugin checks, as the pagers' Only these addresses: its hint while empty.
        const input = el('input');
        input.type = 'text';
        if (setting.type === 'number') input.inputMode = 'decimal';
        else input.spellcheck = false;
        input.id = inputId;
        input.dataset.setting = setting.key;
        input.value = settingText(setting, value, state);
        input.autocomplete = 'off';
        if (setting.hint) input.placeholder = setting.hint;
        if (setting.planned) {
          // The band plan's, until typed: its value shows in the empty field's place.
          const planned = state.fromPlan.includes(setting.key) && typeof value === 'number'
            && value !== setting.default;
          const shown = isFrequency(setting) ? formatFrequency(Number(value)) : String(value);
          input.placeholder = planned ? `${shown}, the band plan's` : "The band plan's";
          input.title = "Empty: the band plan's";
        }
        field.append(input);
      }
      into.append(field);
    }
    if (entry.keys) {
      // The keys after the private formats that they read, above the other settings.
      this.#loraKeys.setRemote(remote);
      const parts = [...form.querySelectorAll('.setting-group')];
      const under = parts.find((part) => entry.notes.some((n) => n.group === /** @type {HTMLElement} */ (part)
        .dataset.group));
      if (under) under.after(this.#loraKeys.element);
      else form.append(this.#loraKeys.element);
    }
    if (entry.settings.length) {
      form.append(el('p', 'note', 'Saved with this receiver; every interface follows a change at once.'));
    }
    if (entry.outputs.length) form.append(...this.#outputsPart(entry, state, remote));
    if (entry.id === SATELLITES_ID) {
      this.#satSettings.draw();
      form.append(this.#satSettings.element);
    }
    if (entry.transmit.length) form.append(...this.#transmitPart(entry));
    const note = el('p', 'note');
    note.id = 'pane-settings-note';
    note.setAttribute('role', 'status');
    note.hidden = true;
    form.append(note);
    // Drawn again as a setting changes, the same plugin's settings keep where they were scrolled to.
    const before = /** @type {HTMLElement | null} */ (this.#panel.querySelector('.pane-settings-body'));
    const scroll = before?.dataset.plugin === entry.id ? before.scrollTop : 0;
    this.#panel.replaceChildren(head, form);
    form.scrollTop = scroll;
    if (!this.#card.hidden && this.#card.dataset.kind === 'why' && this.#whyOpener?.dataset.reply === undefined) {
      this.#whyOpener = this.#panel.querySelector('[data-why]');
      this.#whyOpener?.setAttribute('aria-expanded', 'true');
    }
    // The control that had the focus has it again: by its id, or a described protocol's box or Edit, a close button
    // or Why?.
    const data = focused?.dataset;
    const selector = !focused || !data ? '' : focused.id ? `#${CSS.escape(focused.id)}`
      : data.described !== undefined ? `[data-described="${CSS.escape(data.described)}"]`
        : data.describe !== undefined ? `[data-describe="${CSS.escape(data.describe)}"]`
          : data.close !== undefined ? '[data-close]' : data.why !== undefined ? '[data-why]' : '';
    const again = selector ? this.#panel.querySelector(selector) : null;
    if (again instanceof HTMLElement) again.focus();
  }

  /**
   * The settings' Local outputs part: each output's box and port, and what
   * it serves; shown but not changed on a remote device.
   * @param {PluginEntry} entry
   * @param {PluginState} state
   * @param {boolean} remote
   * @returns {HTMLElement[]}
   */
  #outputsPart(entry, state, remote) {
    const nodes = [el('h3', 'pane-settings-part', 'Local outputs')];
    for (const output of entry.outputs) {
      const current = state.outputs.find((one) => one.name === output.name);
      const row = el('div', 'output-row');
      const label = el('label', 'check');
      const box = el('input');
      box.type = 'checkbox';
      box.id = `po-${entry.id}-${output.name}`;
      box.checked = current?.on === true;
      box.disabled = remote;
      box.dataset.output = output.name;
      label.append(box, ` ${output.label}`);
      const port = el('input');
      port.type = 'text';
      port.inputMode = 'numeric';
      port.id = `po-${entry.id}-${output.name}-port`;
      port.value = String(current?.port ?? output.port);
      port.autocomplete = 'off';
      port.disabled = remote;
      port.dataset.port = output.name;
      port.setAttribute('aria-label', `${output.label} output's port`);
      port.title = `Port on ${OUTPUT_HOST}`;
      row.append(label, port);
      const status = el('p', 'note output-status', outputText(entry, current));
      status.id = `${box.id}-status`;
      box.setAttribute('aria-describedby', status.id);
      nodes.push(row, status);
    }
    const refused = refusedText(state);
    if (refused) nodes.push(el('p', 'note output-status', refused));
    if (entry.keys) {
      const clear = el('p', 'note', 'What your keys decrypt is written there in the clear.');
      clear.id = 'pane-keys-note';
      clear.hidden = !this.#loraKeys.held;
      nodes.push(clear);
    }
    nodes.push(el('p', 'note', remote ? "Set on this computer: a remote device shows them only."
      : `Served on ${OUTPUT_HOST} alone, while ${entry.name} runs, to this computer's programs, such as a `
        + 'feeder; saved with this receiver.'));
    return nodes;
  }

  /**
   * The settings' Transmit part (docs/design/outputs-and-transmit.md, The
   * interface): each of the plugin's transmit functions, its switch off and
   * greyed, and what it does, under a head whose Why? opens a card; the same
   * on every interface. Radiolack does not transmit: nothing here sends a
   * command.
   * @param {PluginEntry} entry
   * @returns {HTMLElement[]}
   */
  #transmitPart(entry) {
    const head = el('div', 'transmit-head');
    const why = el('button', 'why', 'Why?');
    why.type = 'button';
    why.dataset.why = '';
    why.setAttribute('aria-haspopup', 'dialog');
    why.setAttribute('aria-expanded', 'false');
    why.title = 'Why transmission is off';
    head.append(el('h3', 'pane-settings-part', 'Transmit'), why);
    const shared = entry.transmitPart;
    const note = el('p', 'note transmit-note', shared ? `${shared.note} ${TRANSMIT_NOTE.replace('Off: ', '')}`
      : TRANSMIT_NOTE);
    note.id = `pt-${entry.id}-note`;
    /**
     * Settings at their defaults, greyed as their functions' switches.
     * @param {string} id
     * @param {{label: string, value: string}[]} settings
     */
    const greyed = (id, settings) => {
      const fields = el('div', 'transmit-settings');
      settings.forEach((setting, index) => {
        const field = el('div', 'transmit-setting');
        const input = el('input');
        input.type = 'text';
        input.id = `${id}-${index}`;
        input.value = setting.value;
        input.readOnly = true;
        input.setAttribute('aria-disabled', 'true');
        input.setAttribute('aria-describedby', note.id);
        const name = el('label', '', setting.label);
        name.htmlFor = input.id;
        field.append(name, input);
        fields.append(field);
      });
      return fields;
    };
    const rows = entry.transmit.map((fn) => {
      const row = el('div', 'transmit-row');
      const label = el('label', 'check');
      const box = el('input');
      box.type = 'checkbox';
      box.id = `pt-${entry.id}-${fn.id}`;
      box.checked = false;
      box.dataset.transmit = fn.id;
      box.setAttribute('aria-disabled', 'true');
      const line = el('span', 'note', fn.line);
      line.id = `${box.id}-line`;
      box.setAttribute('aria-describedby', `${line.id} ${note.id}`);
      label.append(box, ` ${fn.name}`);
      row.append(label, line);
      return fn.settings.length ? [row, greyed(box.id, fn.settings)] : [row];
    }).flat();
    if (shared?.settings.length) {
      const fields = greyed(`pt-${entry.id}`, shared.settings);
      fields.classList.add('shared');     // every function's, not the last one's
      rows.push(fields);
    }
    return [head, ...rows, note];
  }

  /**
   * Open Why?'s card under its button, or close it when open.
   * @param {HTMLElement} button
   */
  #toggleWhy(button) {
    const id = /** @type {HTMLElement | null} */ (button.closest('[data-plugin]'))?.dataset.plugin;
    if (!id) return;
    if (!this.#card.hidden && this.#card.dataset.kind === 'why') {
      const same = this.#whyOpener === button;
      this.#closeCard();
      if (same) return;
    }
    const card = el('div', 'plugin-card-body');
    const why = this.#entry(id)?.transmitPart?.why;
    card.append(el('h3', '', WHY_CARD.heading),
      ...[...WHY_CARD.paragraphs, ...(why ? [why] : [])].map((text) => el('p', '', text)));
    const actions = el('div', 'actions');
    const close = el('button', 'btn', 'Close');
    close.type = 'button';
    close.dataset.act = 'close';
    actions.append(close);
    card.append(actions);
    this.#openCard(button, id, 'why', card);
    this.#whyOpener = button;
  }

  /** @param {Event} event */
  #onSettingChange(event) {
    const input = /** @type {HTMLInputElement | HTMLSelectElement} */ (event.target);
    if (input instanceof HTMLInputElement && input.dataset.described !== undefined) {
      this.#tickDescribed(input);
      return;
    }
    if (input instanceof HTMLInputElement && (input.dataset.output || input.dataset.port)) {
      this.#onOutputChange(input);
      return;
    }
    const key = input.dataset.setting;
    const owner = /** @type {HTMLElement | null} */ (input.closest('[data-plugin]'));
    const id = owner?.dataset.plugin;
    const setting = id ? this.#entry(id)?.settings.find((one) => one.key === key) : undefined;
    if (!id || !setting) return;
    const typed = input instanceof HTMLInputElement && input.type === 'checkbox' ? input.checked : input.value;
    const checked = settingValue(setting, typed);
    const note = /** @type {HTMLElement | null} */ (this.#panel.querySelector('#pane-settings-note'));
    if ('error' in checked) {
      if (note) { note.textContent = checked.error; note.hidden = false; }
      return;
    }
    if (note) note.hidden = true;
    // A text field typed in lets go, so that the engine's value shows in it; a box or a list keeps the focus.
    if (input instanceof HTMLInputElement && input.type === 'text') input.blur();
    this.#host.stream.sendPlugin(id, { settings: { [setting.key]: checked.value } });
  }

  /**
   * A local output's box or port changed: sent once checked, this
   * computer's interfaces only.
   * @param {HTMLInputElement} input
   */
  #onOutputChange(input) {
    const owner = /** @type {HTMLElement | null} */ (input.closest('[data-plugin]'));
    const id = owner?.dataset.plugin;
    const name = input.dataset.output ?? input.dataset.port;
    const declared = id ? this.#entry(id)?.outputs.some((one) => one.name === name) : false;
    if (!id || !name || !declared || this.#host.stream.remote) return;
    const note = /** @type {HTMLElement | null} */ (this.#panel.querySelector('#pane-settings-note'));
    if (input.dataset.output) {
      this.#host.stream.sendPlugin(id, { outputs: { [name]: { on: input.checked } } });
      return;
    }
    const checked = outputPort(input.value);
    if ('error' in checked) {
      if (note) { note.textContent = checked.error; note.hidden = false; }
      return;
    }
    if (note) note.hidden = true;
    input.blur();
    this.#host.stream.sendPlugin(id, { outputs: { [name]: { port: checked.value } } });
  }

  #drawHandle() {
    if (this.#pressTimer) return;     // drawn once the press ends (#endPress)
    const active = this.#activeIds();
    const drm = this.#hasDrm();
    const show = (active.length > 0 || drm) && this.#folded;
    const total = active.reduce((sum, id) => sum + resultsCount(/** @type {PluginEntry} */ (this.#entry(id)),
      this.#results.get(id)), 0) + (drm ? this.#drmCount() : 0);
    const names = active.map((id) => this.#entry(id)?.name).concat(drm ? ['DRM'] : []).join(', ');
    const key = JSON.stringify([show, total, names]);
    if (key === this.#keys.handle) return;
    this.#keys.handle = key;
    this.#handle.hidden = !show;
    this.#handle.setAttribute('aria-label', `Show the decoders: ${names}, ${total} results`);
    this.#handle.title = `${names}: show the results`;
    this.#handle.replaceChildren(paneIcon('decode'), el('span', 'count', String(total)));
  }

  // The chips under the frequency.

  #drawChips() {
    if (this.#pressTimer) return;     // drawn once the press ends (#endPress)
    const list = chips(this.#entries, this.#state);
    // The band plan's entries, and the downlink that Follow holds the VFO on, such as an ISS event's SSTV.
    const decoded = [...this.#decoded, ...followedEntries(this.#follow, this.#satellites)];
    const suggested = this.#suggesting ? suggestions(decoded, this.#entries, this.#state, this.#reach) : [];
    const key = JSON.stringify([list, suggested]);
    if (key === this.#keys.chips) return;
    this.#keys.chips = key;
    this.#suggested = suggested;
    const open = this.#card.hidden ? null : this.#card.dataset.plugin;
    const active = document.activeElement;
    const focused = active instanceof HTMLElement && this.#chips.contains(active)
      ? { plugin: active.dataset.plugin, suggest: active.dataset.suggest } : null;
    this.#chips.replaceChildren(...list.map((chip) => {
      const b = el('button', chip.lock ? 'plugin-chip lock' : 'plugin-chip');
      b.type = 'button';
      b.dataset.plugin = chip.id;
      b.title = chip.title;
      b.setAttribute('aria-label', chip.title);
      if (chip.lock) {
        b.setAttribute('aria-haspopup', 'dialog');
        b.setAttribute('aria-expanded', String(open === chip.id && this.#card.dataset.kind === 'lock'));
        b.append(paneIcon('lock'));
      } else b.append(el('span', 'dot'));
      b.append(el('span', '', chip.name));
      b.addEventListener('animationend', () => b.classList.remove('pulse'));
      return b;
    }));
    // The suggestion's buttons, outlined in blue with Decode's icon, nothing moving or blinking, in a box of
    // their own that never moves the readout's lines (style.css).
    if (suggested.length) this.#chips.append(this.#suggestionButtons(suggested, open));
    // The chip or suggestion that had the focus keeps it; once gone, its plugin's tab takes it.
    const id = focused?.plugin ?? focused?.suggest;
    if (id) this.#chipOrTab(id, focused?.suggest !== undefined ? 'suggest' : 'plugin')?.focus();
    // A chip's card, the lock's or a suggestion's, whose chip or button is gone closes. The other cards, Why?'s,
    // an entity's and a described protocol's, follow their own settings and rows, not the chips.
    const kind = this.#card.dataset.kind;
    if (open !== null && (kind === 'lock' || kind === 'suggest')) {
      const kept = kind === 'lock' ? list.some((chip) => chip.lock && chip.id === open)
        : suggested.some((suggestion) => suggestion.id === open && suggestion.press === 'card');
      if (!kept) this.#closeCard();
    }
  }

  /**
   * The suggestion's buttons.
   * @param {Suggestion[]} suggested
   * @param {string | undefined | null} open  the plugin whose card is open
   * @returns {HTMLElement}
   */
  #suggestionButtons(suggested, open) {
    const buttons = el('span', 'plugin-suggestions');
    buttons.append(...suggested.map((suggestion) => {
      const b = el('button', 'plugin-suggest');
      b.type = 'button';
      b.dataset.suggest = suggestion.id;
      b.title = suggestion.title;
      b.setAttribute('aria-label', suggestion.title);
      if (suggestion.press === 'card') {
        b.setAttribute('aria-haspopup', 'dialog');
        b.setAttribute('aria-expanded', String(open === suggestion.id && this.#card.dataset.kind === 'suggest'));
      }
      b.append(paneIcon('decode'), el('span', '', suggestion.label));
      return b;
    }));
    return buttons;
  }

  /**
   * A press on a suggestion: it starts its plugin, the pane opening beside
   * the spectrum on a computer and the spectrum staying on one view, or
   * opens its card.
   * @param {string} id
   * @param {HTMLElement} button
   */
  #onSuggest(id, button) {
    const suggestion = this.#suggested.find((one) => one.id === id);
    const entry = this.#entry(id);
    if (!suggestion || !entry) return;
    if (suggestion.press === 'start') {
      this.#start(id, { settings: suggestion.settings, run: true });
      return;
    }
    if (!this.#card.hidden && this.#card.dataset.plugin === id) { this.#closeCard(); return; }
    const holder = this.#state?.holder ?? null;
    const holderName = holder === null ? null : (this.#entry(holder)?.name ?? holder);
    const choices = cardChoices(entry, this.#pluginState(id)?.frequencyHz ?? null, this.#host.sourceTunes(),
      holderName);
    const card = el('div', 'plugin-card-body');
    card.append(el('h3', '', `Decode ${entry.name}`));
    const actions = el('div', 'choices');
    for (const choice of choices) {
      const b = el('button', choice.how === 'reserve' ? 'btn primary' : 'btn', choice.label);
      b.type = 'button';
      b.dataset.act = choice.how;
      b.disabled = !choice.enabled;
      const line = el('div', 'choice');
      line.append(b, el('p', 'note', choice.text));
      actions.append(line);
    }
    card.append(actions);
    this.#openCard(button, id, 'suggest', card);
  }

  /**
   * Start a plugin from here: its tab opens once it runs, beside the
   * spectrum; on one view the spectrum stays, and the handle counts its
   * results.
   * @param {string} id
   * @param {object} changes  the plugin message's
   */
  #start(id, changes) {
    if (this.#host.stream.sendPlugin(id, changes) && !ONE_VIEW.matches) this.#pending = id;
  }

  /** @param {Event} event */
  #onChipClick(event) {
    const target = /** @type {Element} */ (event.target);
    const suggest = /** @type {HTMLElement | null} */ (target.closest('[data-suggest]'));
    if (suggest?.dataset.suggest) { this.#onSuggest(suggest.dataset.suggest, suggest); return; }
    const chip = /** @type {HTMLElement | null} */ (target.closest('[data-plugin]'));
    const id = chip?.dataset.plugin;
    if (!chip || !id) return;
    // A chip held under the press (#startPress) may be gone, its plugin stopped or its receiver released.
    if (chip.classList.contains('lock') ? this.#state?.holder !== id : !isActive(this.#pluginState(id))) return;
    if (!chip.classList.contains('lock')) {
      this.#showPlugin(id);
      return;
    }
    if (!this.#card.hidden) { this.#closeCard(); return; }
    const entry = this.#entry(id);
    if (!entry) return;
    const capture = this.#host.capture();
    const card = el('div', 'plugin-card-body');
    card.append(el('h3', '', `Reserved for ${entry.name}`),
      el('p', '', holdsText(entry.name, this.#shownRadio(), capture?.centreHz ?? null, capture?.rateHz ?? null)));
    const actions = el('div', 'actions');
    const show = el('button', 'btn', `Show ${entry.name}`);
    show.type = 'button';
    show.dataset.act = 'show';
    const release = el('button', 'btn primary', 'Release');
    release.type = 'button';
    release.dataset.act = 'release';
    release.title = `${entry.name} runs on, waiting while the span leaves its frequency`;
    actions.append(show, release);
    card.append(actions);
    this.#openCard(chip, id, 'lock', card);
    release.focus();
  }

  /**
   * Show a card under its chip or button; on one view, a sheet that rises
   * from the bottom edge over a scrim. The card, a non-modal dialog, is
   * named by its heading.
   * @param {HTMLElement} chip
   * @param {string} id
   * @param {'lock' | 'suggest' | 'why' | 'entity' | 'describe' | 'pass'} kind
   * @param {HTMLElement} body
   * @param {number} [x]  where across the chip the card centres, px; its middle by default
   */
  #openCard(chip, id, kind, body, x) {
    this.#card.dataset.plugin = id;
    this.#card.dataset.kind = kind;
    this.#card.classList.toggle('message', kind === 'entity' && (id === NAVTEX_ID || id === ACARS_ID));
    const heading = body.querySelector('h3');
    if (heading) heading.id = 'plugin-card-heading';
    this.#card.replaceChildren(body);
    this.#card.hidden = false;
    this.#cardScrim.hidden = !ONE_VIEW.matches;
    this.#placeCard(chip, kind, x);
    chip.setAttribute('aria-expanded', 'true');
    /** @type {HTMLButtonElement | null} */ (body.querySelector('button:not(:disabled)'))?.focus();
  }

  /**
   * Place the open card by what opened it, for its height: again once an entity's fields fill it.
   * @param {HTMLElement} chip
   * @param {string} kind
   * @param {number} [x]
   */
  #placeCard(chip, kind, x) {
    const oneView = ONE_VIEW.matches;
    const r = chip.getBoundingClientRect();
    if (kind === 'describe') {
      // A wide form: at the window's top, in its middle, scrolled within.
      this.#card.style.top = oneView ? '' : '8px';
      this.#card.style.left = oneView ? '' : `${Math.round(Math.max(8, (window.innerWidth - this.#card.offsetWidth) / 2))}px`;
    } else {
      this.#card.style.top = oneView ? '' : `${Math.round(r.bottom + 6)}px`;
      this.#card.style.left = oneView ? ''
        : `${Math.round(Math.max(8, Math.min(r.left + (x ?? r.width / 2) - 150, window.innerWidth - 308)))}px`;
      // Without room under its chip, the card stands above it, within the window even where a row lies beyond its edge.
      const lowest = window.innerHeight - 8 - this.#card.offsetHeight;
      if (!oneView && r.bottom + 6 > lowest) {
        this.#card.style.top = `${Math.round(Math.max(8, Math.min(r.top - 6 - this.#card.offsetHeight, lowest)))}px`;
      }
    }
  }

  /** @param {Event} event */
  #onCardClick(event) {
    const act = /** @type {HTMLElement | null} */ (/** @type {Element} */ (event.target).closest('[data-act]'))
      ?.dataset.act;
    const id = this.#card.dataset.plugin;
    if (!id) return;
    if (act === 'show') {
      this.#closeCard();
      this.#showPlugin(id);
      /** @type {HTMLElement | null} */ (this.#tabs.querySelector(`[data-tab="${CSS.escape(id)}"]:not([data-radio])`))
        ?.focus();
    }
    else if (act?.startsWith('described-')) this.#onDescribedAct(act, /** @type {Element} */ (event.target));
    else if (act === 'close') this.#closeCardToOpener();
    else if (act === 'pass-skip' || act === 'pass-schedule') {
      const open = this.#passOpen;
      const scheduled = open && scheduledPass(this.#schedule, Number(open.key), open.pass.riseS ?? open.pass.highestS);
      if (scheduled) this.#host.stream.schedule(passCommand(scheduled, act === 'pass-schedule'));
    }
    else if (act === 'name') this.#saveEntityName();
    else if (act === 'release') {
      this.#closeCardToOpener();
      this.#host.stream.sendPlugin(id, { reserve: false });
    }
    else if (act === 'run' || act === 'reserve') {
      this.#closeCardToOpener();
      this.#start(id, act === 'reserve' ? { reserve: true } : { run: true });
    }
  }

  /**
   * Close the card, the focus going back to what opened it: an entity's row, Why?'s or Reply's button, a
   * described protocol's Edit, the lock's chip or the suggestion's button, or the plugin's tab once they are gone.
   */
  #closeCardToOpener() {
    const kind = this.#card.dataset.kind;
    const id = this.#card.dataset.plugin ?? '';
    const carded = this.#carded;
    const opener = kind === 'why' ? this.#whyOpener : kind === 'describe' ? this.#describedOpener()
      : kind === 'pass' ? this.#timeline?.element ?? null
      : kind === 'lock' ? this.#chipOrTab(id, 'plugin') : kind === 'suggest' ? this.#chipOrTab(id, 'suggest') : null;
    this.#closeCard();
    if (carded !== null) this.#focusPick(carded);
    else opener?.focus();
  }

  /**
   * A plugin's chip or suggestion's button under the frequency, or else its tab.
   * @param {string} id
   * @param {'plugin' | 'suggest'} kind
   * @returns {HTMLElement | null}
   */
  #chipOrTab(id, kind) {
    return /** @type {HTMLElement | null} */ (this.#chips.querySelector(`[data-${kind}="${CSS.escape(id)}"]`)
      ?? this.#tabs.querySelector(`[data-tab="${CSS.escape(id)}"]:not([data-radio])`));
  }

  #closeCard() {
    if (this.#card.hidden) return;
    this.#card.hidden = true;
    this.#cardScrim.hidden = true;
    this.#card.replaceChildren();
    this.#describing = null;
    if (this.#passOpen) {
      this.#passOpen = null;
      if (this.#tab === SATELLITES_ID) queueMicrotask(() => this.#drawBody());     // the pass's frame goes
    }
    const openers = this.#panel.querySelectorAll('[data-why], [data-describe]');
    for (const opener of [...this.#chips.querySelectorAll('[aria-haspopup]'), ...openers]) {
      opener.setAttribute('aria-expanded', 'false');
    }
    this.#whyOpener?.setAttribute('aria-expanded', 'false');
    this.#whyOpener = null;
    if (this.#carded !== null) {
      // The row's button and highlight follow at once; the table is drawn again at its next change.
      const row = this.#body.querySelector(`tr[data-key="${CSS.escape(this.#carded)}"]`);
      // On the ISM sensors' map, its sensor stays selected.
      if (!this.#mapShown || this.#carded !== this.#selected) row?.classList.remove('picked');
      row?.querySelector('.pick')?.setAttribute('aria-expanded', 'false');
      this.#carded = null;
      if (this.#tab === NAVTEX_ID) {
        this.#keys.body = '';       // its station's rows picked out again, whatever the rows' classes were changed to
        queueMicrotask(() => this.#drawBody());
      }
    }
  }

  /**
   * Open an entity's card under its row's button, for a plugin whose
   * entities have one (`hasCards`): its name, which the user changes,
   * where it takes one, and its fields; on one view, a sheet.
   * @param {PluginEntry} entry
   * @param {string} key  the entity's
   * @param {HTMLElement} opener  its row's button
   */
  #openEntityCard(entry, key, opener) {
    const kept = this.#results.get(entry.id);
    const entity = kept ? namedEntities(entry.id, kept.entities, this.#entityNames).find((one) => one.key === key)
      : undefined;
    const nameKey = entity?.fields.name_key;
    if (!entity || (entry.names && typeof nameKey !== 'string')) return;
    const named = typeof nameKey === 'string';
    if (!this.#card.hidden) this.#closeCard();
    const card = el('div', 'plugin-card-body');
    const navtex = entry.id === NAVTEX_ID;
    card.append(el('h3', '', navtex ? `${stationName(entity.fields)} · ${entity.fields.identity}`
      : named ? entity.key : entityName(entity)));
    const field = el('div', 'field');
    const label = el('label', '', navtex ? nameLabel(entity.fields) : 'Name');
    label.htmlFor = 'plugin-card-name';
    const input = el('input');
    input.id = 'plugin-card-name';
    input.type = 'text';
    input.maxLength = NAME_MAX;
    input.autocomplete = 'off';
    input.spellcheck = false;
    const name = typeof entity.fields.name === 'string' ? entity.fields.name : '';
    input.value = name;
    input.dataset.entityName = name;
    if (navtex && typeof entity.fields.station === 'string') input.placeholder = entity.fields.station;
    field.append(label, input);
    const list = el('dl', 'map-details');
    const actions = el('div', 'actions');
    const close = el('button', 'btn', 'Close');
    close.type = 'button';
    close.dataset.act = 'close';
    const save = el('button', 'btn primary', 'Save');
    save.type = 'button';
    save.dataset.act = 'name';
    actions.append(...(named ? [close, save] : [close]));
    const status = el('p', 'note entity-status');
    status.setAttribute('role', 'status');
    status.hidden = true;
    // NAVTEX's message first, whose station's name comes after it.
    card.append(...(navtex ? [list, field, status, actions]
      : named ? [field, list, status, actions] : [list, actions]));
    this.#openCard(opener, entry.id, 'entity', card);
    if (named) this.#card.dataset.nameKey = nameKey;
    else delete this.#card.dataset.nameKey;
    this.#carded = key;
    opener.closest('tr')?.classList.add('picked');
    this.#drawEntityCard(entry, [entity], this.#clock(entry.id));
    this.#placeCard(opener, 'entity');
    (named && !navtex ? input : close).focus();
  }

  /**
   * The open card's entity as its plugin's results bring it: its fields,
   * and its name while its field has not the focus; the card closes once
   * the entity leaves.
   * @param {PluginEntry} entry
   * @param {import('./stream.js').PluginEntity[]} entities  with their names
   * @param {number} now
   */
  #drawEntityCard(entry, entities, now) {
    if (this.#carded === null || this.#card.dataset.plugin !== entry.id) return;
    const entity = entities.find((one) => one.key === this.#carded);
    if (!entity) { this.#closeCard(); return; }
    const list = this.#card.querySelector('dl');
    const details = entry.id === LORA_ID ? loraDetails(entity, entry.groups, now, this.#units)
      : entry.id === NAVTEX_ID ? navtexDetails(entity, now)
        : entry.id === ACARS_ID ? acarsDetails(entity, this.#units) : cardDetails(entity, now, this.#units);
    const text = JSON.stringify(details);
    if (list instanceof HTMLElement && list.dataset.shown !== text) {
      list.dataset.shown = text;
      list.replaceChildren(...details.map((detail) => {
        const long = 'long' in detail && detail.long, wide = 'wide' in detail && detail.wide;
        const item = el('div', long ? 'long' : wide ? 'wide' : '');
        const value = el('dd');
        // NAVTEX's characters lost stand out of its text.
        if (entry.id === NAVTEX_ID && long) {
          value.append(...lostParts(detail.value).map((part) => (part.lost ? el('mark', '', part.text) : part.text)));
        } else if (entry.id === ACARS_ID && long) {
          value.append(...missingParts(detail.value)
            .map((part) => (part.missing ? el('mark', '', part.text) : part.text)));
        } else value.textContent = detail.value;
        item.append(el('dt', '', detail.name), value);
        return item;
      }));
    }
    const input = this.#card.querySelector('input[data-entity-name]');
    const name = typeof entity.fields.name === 'string' ? entity.fields.name : '';
    if (input instanceof HTMLInputElement && document.activeElement !== input && input.dataset.entityName !== name) {
      input.value = name;
      input.dataset.entityName = name;
    }
  }

  /**
   * The settings' described protocols, under their heading: a box each,
   * which reads it or not, its line and its Edit, then "Describe a
   * protocol…", 20 at most.
   * @param {boolean | string | number} text  the setting's value
   * @returns {HTMLElement[]}
   */
  #describedPart(text) {
    const list = readDescriptions(text);
    /** @type {HTMLElement[]} */
    const nodes = [];
    if (!list.length) nodes.push(el('p', 'note', 'None yet: describe a protocol that no box reads.'));
    for (const description of list) {
      const row = el('div', 'described-item');
      const label = el('label', 'check');
      const box = el('input');
      box.type = 'checkbox';
      box.checked = description.on === true;
      box.dataset.described = description.name;
      label.append(box, ` ${description.name}`);
      const edit = el('button', 'link', 'Edit');
      edit.type = 'button';
      edit.dataset.describe = description.name;
      edit.setAttribute('aria-label', `Edit ${description.name}`);
      edit.setAttribute('aria-haspopup', 'dialog');
      row.append(label, edit, el('p', 'note', summary(description)));
      nodes.push(row);
    }
    const add = el('button', 'btn', 'Describe a protocol…');
    add.type = 'button';
    add.dataset.describe = '';
    add.setAttribute('aria-haspopup', 'dialog');
    add.disabled = list.length >= DESCRIBED_LIMIT;
    if (add.disabled) add.title = `${DESCRIBED_LIMIT} described protocols at most`;
    nodes.push(add);
    return nodes;
  }

  /**
   * The setting's described protocols as the plugin shown keeps them.
   * @param {string} id
   */
  #descriptions(id) {
    return readDescriptions(this.#pluginState(id)?.settings[DESCRIBED_KEY]);
  }

  /**
   * A described protocol's box, ticked or not: the whole text sent again.
   * @param {HTMLInputElement} box
   */
  #tickDescribed(box) {
    const id = /** @type {HTMLElement | null} */ (box.closest('[data-plugin]'))?.dataset.plugin;
    const name = box.dataset.described;
    if (!id || name === undefined) return;
    const text = tickedText(this.#descriptions(id), name, box.checked);
    // A text beyond what a command carries is not sent: the server would close the stream.
    const why = tooLong(text);
    if (why) {
      box.checked = !box.checked;
      const note = /** @type {HTMLElement | null} */ (this.#panel.querySelector('#pane-settings-note'));
      if (note) { note.textContent = why; note.hidden = false; }
      return;
    }
    this.#host.stream.sendPlugin(id, { settings: { [DESCRIBED_KEY]: text } });
  }

  /**
   * Open the card of a described protocol, by its Edit, or of a new one.
   * @param {HTMLElement} opener  its button, whose `data-describe` names the protocol, or is empty
   */
  #openDescribed(opener) {
    const id = /** @type {HTMLElement | null} */ (opener.closest('[data-plugin]'))?.dataset.plugin;
    if (!id) return;
    const name = opener.dataset.describe || null;
    const description = name === null ? null : this.#descriptions(id).find((one) => one.name === name) ?? null;
    if (name !== null && !description) return;
    if (!this.#card.hidden) this.#closeCard();
    const form = formOf(description);
    this.#describing = { id, editing: name, on: form.on, timings: { ...form.timings }, sentFrom: null,
      saved: null, removing: false };
    this.#openCard(opener, id, 'describe', drawForm(form, name));
    opener.setAttribute('aria-expanded', 'true');
    /** @type {HTMLElement | null} */ (this.#card.querySelector('[data-d="name"]'))?.focus();
  }

  /** The button that opened the described protocol's card, in the settings. */
  #describedOpener() {
    const editing = this.#describing?.editing;
    if (editing === undefined) return null;
    return /** @type {HTMLElement | null} */ (this.#panel.querySelector(
      `[data-describe="${CSS.escape(editing ?? '')}"]`));
  }

  /**
   * Draw the card again from what was typed, a field's row added or
   * removed, or another coding or check chosen; the focus then goes where
   * the change was.
   * @param {((form: import('./described.js').DescriptionForm) => void) | null} change
   * @param {string} [focus]  the `data-d` of the control to focus, or "row:N" for a row's first
   */
  #redrawDescribed(change, focus) {
    const describing = this.#describing;
    const body = /** @type {HTMLElement | null} */ (this.#card.querySelector('.described-form'));
    if (!describing || !body) return;
    const form = readForm(body, describing.on);
    // The timings typed stay for a coding chosen again.
    for (const [timing, value] of Object.entries(form.timings)) {
      if (value !== '') describing.timings[timing] = value;
    }
    form.timings = /** @type {typeof form.timings} */ ({ ...form.timings, ...describing.timings });
    change?.(form);
    const scroll = this.#card.scrollTop;
    const drawn = drawForm(form, describing.editing);
    const heading = drawn.querySelector('h3');
    if (heading) heading.id = 'plugin-card-heading';
    this.#card.replaceChildren(drawn);
    this.#card.scrollTop = scroll;
    const row = focus?.startsWith('row:') ? Number(focus.slice(4)) : null;
    const target = row !== null
      ? this.#card.querySelectorAll('.described-field')[row]?.querySelector('input, select')
        ?? this.#card.querySelector('[data-act="described-add"]')
      : focus ? this.#card.querySelector(`[data-d="${focus}"]`) : null;
    if (target instanceof HTMLElement) target.focus();
  }

  /**
   * One of the described protocol's card's buttons.
   * @param {string} act
   * @param {Element} target
   */
  #onDescribedAct(act, target) {
    const describing = this.#describing;
    if (!describing) return;
    if (act === 'described-add') {
      this.#redrawDescribed((form) => form.fields.push(blankField(nextBit(form.fields))),
        `row:${this.#card.querySelectorAll('.described-field').length}`);
    } else if (act === 'described-drop') {
      const row = Number(/** @type {HTMLElement | null} */ (target.closest('.described-field'))?.dataset.row);
      if (!Number.isInteger(row)) return;
      this.#redrawDescribed((form) => form.fields.splice(row, 1), `row:${row}`);
    } else if (act === 'described-save') this.#saveDescribed();
    else if (act === 'described-remove') {
      const button = /** @type {HTMLElement} */ (target.closest('button'));
      if (!describing.removing) {
        // A second press removes it.
        describing.removing = true;
        button.textContent = 'Remove it';
        button.setAttribute('aria-label', `Press again to remove ${describing.editing}`);
        return;
      }
      const list = this.#descriptions(describing.id);
      describing.saved = null;
      this.#sendDescribed(changedText(list, null, describing.editing));
    }
  }

  /** Save: the form checked, then the whole text sent; the card closes once the plugin keeps it. */
  #saveDescribed() {
    const describing = this.#describing;
    const body = /** @type {HTMLElement | null} */ (this.#card.querySelector('.described-form'));
    if (!describing || !body) return;
    const list = this.#descriptions(describing.id);
    const others = list.filter((one) => one.name !== describing.editing).map((one) => one.name);
    const checked = described(readForm(body, describing.on), others);
    if ('error' in checked) {
      this.#describedStatus(checked.error);
      return;
    }
    const kept = list.find((one) => one.name === describing.editing);
    if (kept && sameDescription(kept, checked.value)) {
      const opener = this.#describedOpener();
      this.#closeCard();
      opener?.focus();
      return;
    }
    if (!kept && list.length >= DESCRIBED_LIMIT) {
      this.#describedStatus(`${DESCRIBED_LIMIT} described protocols at most`);
      return;
    }
    describing.saved = checked.value.name;
    this.#sendDescribed(changedText(list, checked.value, describing.editing));
  }

  /**
   * Send the setting's new text; the card waits for the plugin's state.
   * @param {string} text
   */
  #sendDescribed(text) {
    const describing = this.#describing;
    if (!describing) return;
    // A text beyond what a command carries is not sent: the server would close the stream.
    const why = tooLong(text);
    if (why) {
      describing.saved = null;
      this.#describedStatus(why);
      return;
    }
    describing.sentFrom = String(this.#pluginState(describing.id)?.settings[DESCRIBED_KEY] ?? '');
    this.#describedStatus('Saving…');
    this.#host.stream.sendPlugin(describing.id, { settings: { [DESCRIBED_KEY]: text } });
  }

  /** A plugins state came: the card that Save or Remove sent closes once its plugin's text changed. */
  #describedSaved() {
    const describing = this.#describing;
    if (!describing || describing.sentFrom === null) return;
    const now = String(this.#pluginState(describing.id)?.settings[DESCRIBED_KEY] ?? '');
    if (now === describing.sentFrom) return;
    const saved = describing.saved;
    this.#closeCard();
    // The focus goes back to the settings: the protocol's Edit, or Describe a protocol… once removed.
    const name = saved;
    const opener = name === null ? null
      : this.#panel.querySelector(`[data-describe="${CSS.escape(name)}"]`);
    /** @type {HTMLElement | null} */ (opener ?? this.#panel.querySelector('[data-describe=""]'))?.focus();
  }

  /**
   * The described protocol's card's line: why Save refused, or that it saves.
   * @param {string} text
   */
  #describedStatus(text) {
    const status = /** @type {HTMLElement | null} */ (this.#card.querySelector('.described-status'));
    if (!status) return;
    status.textContent = text;
    status.hidden = false;
  }

  /**
   * Send the open card's name for its entity, "" forgetting it, then close the card; while the stream is
   * closed, nothing goes: the card stays, with what was typed, and says so.
   */
  #saveEntityName() {
    const id = this.#card.dataset.plugin;
    const nameKey = this.#card.dataset.nameKey;
    const carded = this.#carded;
    const input = this.#card.querySelector('input[data-entity-name]');
    if (!id || !nameKey || carded === null || !(input instanceof HTMLInputElement)) return;
    if (!this.#host.stream.setEntityName(id, nameKey, input.value.trim())) {
      const status = /** @type {HTMLElement | null} */ (this.#card.querySelector('.entity-status'));
      if (status) {
        status.textContent = 'Not saved: no connection to the engine. Save again once it is back.';
        status.hidden = false;
      }
      return;
    }
    this.#closeCard();
    this.#focusPick(carded);
  }

  /** @param {string} key  the entity whose row's button takes the focus */
  #focusPick(key) {
    /** @type {HTMLElement | null} */ (this.#body.querySelector(`tr[data-key="${CSS.escape(key)}"] .pick`))?.focus();
  }
}
