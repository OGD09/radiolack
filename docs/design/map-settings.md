# The map's settings

Designed with the owner on 2026-12-07, one question at a time, after
0.36.0, on a mock-up of the map's buttons and settings. The maps of the
plugins' pane, ADS-B's and APRS's, are described in
[`plugins.md`](plugins.md), from [The map](plugins.md#the-map) to [Where
the rings' colour stands](plugins.md#where-the-rings-colour-stands-2026-12-06);
this file changes where their settings are set, the map's buttons, and
adds a satellite background and three settings.

Goal, in the owner's words: the map's settings set from the map itself,
through a settings button in the map; the map's buttons smaller and
smoother; some settings shared by every plugin, the antenna's position
for one, and others each plugin's own, the range rings and their colour,
and the background, which may be a satellite one.

Rules it keeps:

- Online backgrounds are chosen from this computer alone, as the
  network options are ([`plugins.md`](plugins.md), Network options): the
  tile servers learn this computer's address, never a remote device's.
- A custom tile server's address, which may hold a key, and a tile
  file's path stay on this computer: never on a remote device, in the
  log or a problem report.
- The antenna's position is set from this computer alone, never in a
  problem report.
- No tile is fetched but those that a map shows; no key is shipped.
- Tests reach no network, the satellite's server included.
- English in the interface; no emoji; the interface's visual style.

## Decisions

Taken with the owner on 2026-12-07, in this order.

1. **Where each setting lives** (option A of three). Shared by every
   map, set from this computer alone, as today: the antenna's position.
   Each plugin's own, kept by the engine, set from this computer alone
   and read-only on a remote device: the background, Natural Earth,
   OpenStreetMap, Satellite, the custom tile server or the tile file;
   the custom server and the tile file stay defined once, for every map,
   each map choosing only which background it shows. Each plugin's own
   and each interface's own, kept with its preferences, a remote
   device's included: the range rings and their colour. The units stay
   in Decode, shared by the maps, the tables and the journals, each
   interface's own. Today's background, rings and colour become each
   plugin's: nothing is lost. Set aside: every setting each plugin's and
   kept by the engine, shared by every interface, which a remote device
   could change and which loses each device's own rings; every setting
   each interface's, the background included, through which a remote
   device would have this computer reach tile servers.
2. **The satellite background**: EOX's Sentinel-2 cloudless of 2016, the
   one source found whose terms allow it, read on 2026-12-07 ([The
   satellite background](#the-satellite-background)). Set aside: EOX's
   later years, under a non-commercial licence; the IGN's aerial
   photographs of France, whose layer's licence was not confirmed;
   Esri's World Imagery, Google's, Bing's, Mapbox's and MapTiler's,
   which need an account or a key, or exclude a cache. Any of them stays
   the user's to give as a custom tile server, under its own terms.
3. **The settings in the map** (option A of three): a Map settings
   button under the map's other buttons opens a card in the map, on the
   computer, or a sheet from the bottom edge on one view; this plugin's
   map first, then every map's; Decode loses its Map part and keeps its
   Units, without the rings. Set aside: the map's settings inside the
   plugin's settings card, which mixes decoding and display; Decode
   keeping the shared part, two places to look.
4. **The buttons and their smoothness**, in full: smaller buttons, + and
   − joined, the iPhone's page zoom kept off them, the zoom animated,
   presses gathered, the wheel smoothed, the recentring, the arrow keys'
   moves and a finger's flick gliding, and none of it under "reduce
   motion". Set aside: the zoom animated alone; the sizes alone.
5. **Three more settings**, each plugin's and each interface's own: the
   background's dimming, the labels and the tracks' length. Set aside: a
   heading-up map, which turns the drawing, the labels, the tiles and
   the gestures for little use at a fixed station; a distance unit of
   the map's own, already set aside on 2026-12-06; the reception's
   coverage, the farthest position heard in each direction, which the
   owner did not tick.

## The buttons

What was rough, read in `mapview.js` and `style.css` at 0.36.0:

- +, − and Centre on the antenna were 44 px squares, 6 px apart, with a
  mouse as with a finger: 144 px tall and 46 px wide halfway up the
  map's right edge, over its aircraft and stations.
- + and − jumped a whole zoom level at once, the wheel by up to a level
  per event, and the recentring, on the antenna or on an entity, moved
  the view at once: the eye loses where it was.
- The arrow keys moved the view by a quarter at once; a finger's drag
  stopped dead at its lift.
- The buttons lacked `touch-action: manipulation`: two quick taps on +
  may zoom the iPhone's page rather than the map.
- Without a position, the antenna's button sent to Decode.

What changes:

- **The column**: + and − joined in one group, a line between them, then
  Centre on the antenna, then Map settings, 8 px between the groups,
  still at the right, halfway up, where one thumb reaches them. With a
  mouse, each button is 28 px square, a 16 px icon: 128 px tall and
  30 px wide in all. On a touch screen (`pointer: coarse`), 36 px drawn,
  an 18 px icon and 10 px between the groups, and 44 px to the finger,
  the target reaching 4 px beyond the drawing; WCAG 2.2's 2.5.8 asks
  24 px, which both pass. The map's foot keeps clear of the column, its
  right edge following its width.
- **Map settings**' icon is two sliders, drawn as the others are, its
  button `aria-expanded` and pressed while its settings show.
- **No page zoom**: `touch-action: manipulation` on the buttons.
- **The zoom glides**: +, −, the double click, the double tap and the
  keyboard's + and − move the zoom to their target in 200 ms, easing
  out; a press during the glide adds a level to the target rather than
  to the view of the moment, so that three quick presses make three
  levels. The wheel adds its fraction to the target, which the view
  reaches in 120 ms, so that a wheel's notches make one movement. The
  point under the pointer stays under it all along, as today. A pinch
  follows the fingers, as today, without a glide.
- **The recentring glides**, on the antenna or on an entity, in 300 ms,
  panning and zooming together, when the target lies within four of the
  map's widths at the view's zoom; farther, it moves at once, as a
  glide across the world would show nothing.
- **The arrow keys glide** by their quarter in 150 ms, a key held
  adding a quarter each time it repeats.
- **A finger's flick carries on**: a drag lifted faster than 0.3 px/ms,
  over its latest 100 ms, slows to a stop, its speed decaying with a
  time constant of 325 ms, as phones do; any press stops it.
- **Reduce motion**: under `prefers-reduced-motion: reduce`, every
  move is at once and a flick stops at its lift.
- **During a glide**, the map draws each frame from what it holds: the
  tiles in memory and their ancestors; it asks the server only for the
  tiles of the view where the glide ends, as OpenStreetMap's policy
  asks only for the tiles shown. The drawing costs the processor for
  the glide's fraction of a second, WebKitGTK painting on it.
- A press on the antenna's button without a position says where to set
  it: "Set the antenna's position in Map settings first".

`map.js` gains the glide's arithmetic, apart from the drawing, for the
tests in Node: the easing, the target that presses gather, the view
between two, the decay of a flick and when a recentring jumps.

## The settings in the map

**Map settings** opens, on the computer and in a remote device's
browser, a card inside the map, at its top right beside the buttons,
290 px wide at most and as tall as the map leaves, scrolling within under
its head, which keeps the close button in sight; on
one view, a sheet from the bottom edge over a scrim, as the plugin's
settings are ([`plugins.md`](plugins.md), Where the iPhone's pane
stands). The close button, Escape, a press on Map settings again, or on
the scrim, closes it, and the focus goes back to the button; a press on its text
keeps the focus in it, so that Escape still closes it, and no key
pressed in it, on its text or its buttons, reaches the window's
shortcuts behind it: the arrows tune nothing, + and − zoom nothing.
It shows the map of the plugin shown; a tab changed shows the other
plugin's.

Its head is "Map settings", then two parts:

- **ADS-B's map** (the plugin's name), "this map only":
  - Background: Natural Earth (offline), OpenStreetMap (online),
    Satellite (online), Custom tile server (online), Tile file
    (offline). Custom and Tile file without one kept bring the focus to
    their field in the part below. A remote device's is disabled, with
    "Chosen on the computer that runs Radiolack."
  - Range rings: Automatic, None, Every 10, 25, 50 or 100 in the
    distance unit, as Decode's were.
  - Ring colour: the seven colours of 2026-12-06 as round swatches, a
    radio group named "Ring colour", each named by its colour.
  - Dimming, Labels and Tracks ([Three more settings](#three-more-settings)).
- **Every map**, "shared":
  - Antenna latitude and longitude, Forget, and the note that Decode's
    Map part had; read-only on a remote device, whose note says the
    computer that runs Radiolack sets it, Forget hidden.
  - Custom tile server, its address and attribution and Use this
    server; Tile file, its path and Use this file, and why it cannot be
    read; each with Decode's notes of 2026-12-06. Hidden on a remote
    device.

`mappart.js` becomes `mapsettings.js`, one per map, which builds the
card's fields rather than finding Decode's by their ids; `mapview.js`
holds the button and the card's place; `pane.js` hands each map its
plugin and the stream, and nothing else changes there, as another pull
request reorders its tabs.

**Decode** keeps Units, Distance, Altitude, Speed and Vertical rate,
without Range rings and Ring colour, and its note ends: "Each map's
background, range rings and the antenna's position are set from the
map itself, under Map settings." Its Map part leaves.

The antenna's position is then set from a map, which shows while a
plugin with a map runs: it serves the maps alone.

## Where each setting is kept

**The antenna's position**: unchanged, the engine's `antenna_position`.

**The background, each plugin's**, in the engine's `map_tiles`:

- The saved settings keep the custom server and the tile file as today,
  and, under `maps`, each plugin's source by its id: `{"adsb":
  "satellite", "aprs": "osm"}`. A file saved before keeps a `source`:
  read, it becomes the source of every shipped plugin; a plugin without
  one, as one added later, shows Natural Earth.
- The state `map_tiles` gains `maps`, by plugin id, each its `source`,
  `key`, `attribution`, `min_zoom` and `max_zoom`, as the state's own
  fields describe the background today; those own fields stay, as the
  first shipped plugin's, for an older interface. A remote device's
  state leaves out the custom server and the file as today.
- The command `map_tiles` gains `plugin`, a shipped plugin's id, whose
  background `source` then sets; without it, as an older interface
  sends it, `source` sets every plugin's. The custom server and the
  file given replace those kept, whatever the plugin. A remote device's
  is refused, as today.
- The tiles' route serves the tiles of any background that a plugin's
  map shows, by its key, four at most (OpenStreetMap, Satellite, the
  custom server, the file): one plugin's choice keeps the others'
  served.
- The problem report names each plugin's background without an address:
  "Map backgrounds: ADS-B, Sentinel-2 satellite, online; APRS, Natural
  Earth, offline".
- No new protocol version: an older interface ignores `maps` and draws
  the first plugin's background on every map; an older engine refuses
  `plugin` as an unknown field, which the interface shows as any
  refusal.

**The rings, their colour and the three settings, each plugin's**, in
the interface's preferences, one text per plugin, `map.ID` (`map.adsb`,
`map.aprs`), so that the preferences' hundred values hold many plugins:
`rings=auto;colour=blue;dim=strong;labels=name;tracks=full`, each field
checked on reading, an unknown or missing one taking its default. A
plugin without `map.ID` takes the interface's `rings` and `ringColour`
of 2026-12-06, then the defaults: today's choice becomes every map's
without a migration, and an older interface on the same device still
reads its own. A change writes that plugin's text alone. Each
interface's own, a remote device's included, as the units are.

## The satellite background

The sources' terms, read on 2026-12-07 (no tile fetched):

| Source | Terms | Key | Coverage | Kept |
|---|---|---|---|---|
| EOX, Sentinel-2 cloudless 2016 (`s2cloudless_3857`) | CC BY 4.0; EOX invites direct use of its service endpoints in an application, with the year's attribution; rate limited under heavy load, without figures | none | the world, 10 m a pixel, Web Mercator, zooms 0 to 21, JPEG | yes |
| EOX, 2018 to 2025 | CC BY-NC-SA 4.0: non-commercial, share-alike | none | the same, newer | no |
| IGN, Géoplateforme's aerial photographs | the site's licence is Etalab 2.0, the layer's not confirmed; its WMTS has no usage limit | not stated | France and its overseas parts, finer than a metre | no |
| Esri World Imagery | Esri's Master License Agreement; its developer pages ask for an ArcGIS account; "not intended to be used to export tiles for offline" | account | the world, to 0.3 m | no |
| NASA GIBS | no licence named, an acknowledgement asked | none | daily images, clouds, 250 to 30 m | no |
| Google, Bing, Mapbox, MapTiler | their SDKs or a key, commercial terms | yes | — | no |

**Satellite (online)** is a source of its own in `tiles.py`, beside
OpenStreetMap:

- Its tiles: EOX's REST template for `s2cloudless_3857` in the
  GoogleMapsCompatible set, `{z}/{y}/{x}.jpg`, by `https://`; the pull
  request checks with the owner, on the owner's computer, that EOX
  serves it by HTTPS, and keeps no `http://` address, which would show
  the places viewed to the network.
- Its attribution, as EOX words it for 2016: "EOxCloudless
  https://cloudless.eox.at by EOX IT Services GmbH (Contains modified
  Copernicus Sentinel data 2016 & 2017)", at the map's top right over a
  dark ground, wrapping on a phone.
- Its zooms: 0 to 14, where 10 m make about a pixel at France's
  latitudes; past 14 the map enlarges the tiles to 17, as a tile file's
  deepest, which spares EOX's service the requests that would show
  nothing finer.
- The fetching, the cache and the checks are OpenStreetMap's, under the
  same rules: only the tiles shown, the caching headers honoured, 200
  MiB shared, the image type read from its bytes.
- The imagery is of 2016 and 10 m: the README says so, and that a
  sharper or newer one is the user's to give as a custom server, under
  its terms.
- README.md's legal notice, which names the tile servers among the
  connections and OpenStreetMap among the third parties, names EOX and
  the Copernicus programme too; `tests/test_legal_notice.py` keeps the
  two copies equal.

## Three more settings

Each plugin's map, each interface's own, in `map.ID`:

- **Dimming** of the tiles under the map's drawing: Strong, 45%, today's
  and the default; Light, 20%; None. Natural Earth, which has no tiles,
  shows it greyed. The rings' casing keeps them apart from the tiles
  whatever the dimming (2026-12-06).
- **Labels**: Names, today's and the default, each entity's call sign or
  name, the selected one's altitude beside it; Names and altitudes, the
  altitude beside each, as long as it does not cover another label,
  the selected one's first; None, the selected one's alone.
- **Tracks**: the plugin's, today's and the default, named by its
  length (2 min for ADS-B, 1 h for APRS); a quarter of it (30 s, 15
  min); None. Never longer than the plugin keeps (`track_s`). On the
  satellites' map, the selected satellite's ground track for one orbit
  is drawn whatever Tracks says, which keeps its meaning for the way
  each satellite came, the owner's choice of 2026-12-09
  ([`plugins.md`](plugins.md), Where the satellites' views stand).

## Pull requests

Each with its tests, README.md and this file's "Where … stands", in
this order; the second and the third touch the same files, one after
the other.

1. **This design**, with its row in [`scoping.md`](scoping.md).
2. **The buttons** ([The buttons](#the-buttons)): the column, the sizes,
   the glides, the flick and reduce motion, in `mapview.js`, `map.js`
   and `style.css`, without the settings button. Tests: the glide's
   arithmetic in Node (`tests/test_map.py`); the browser tests, the
   buttons' sizes with a mouse and on a touch screen, three presses
   making three levels, reduce motion moving at once.
3. **The settings in the map** ([The settings in the
   map](#the-settings-in-the-map)): the button, the card and the sheet,
   `mapsettings.js`, Decode's Map part and its rings leaving, the rings
   and their colour each plugin's in `map.ID`. The background stays
   shared meanwhile, in the card's Every map part. Tests: `map.ID`'s
   reading and writing in Node; the browser tests of Decode's Map part
   moved to the card, a remote device's read-only fields, each map's
   rings apart.
4. **The background, each plugin's** ([Where each setting is
   kept](#where-each-setting-is-kept)): the engine's `maps`, its saved
   form and the file saved before, the command's `plugin`, the state's
   `maps`, the tiles' route for the backgrounds in use, the problem
   report, `protocol.md`; Background moves to the plugin's part. Tests:
   the engine's (each plugin's source, the old file read, a remote
   device refused, the route serving every key in use and refusing the
   others) and the browser's (two maps, two backgrounds).
5. **Satellite** ([The satellite background](#the-satellite-background)):
   the source, its template, attribution and zooms, the README and its
   legal notice. Tests: `tiles.py`'s with a stand-in server, never EOX's.
6. **Three more settings** ([Three more settings](#three-more-settings)):
   in the interface alone. Tests in Node and the browser.

## Where it stands

### The buttons (2026-12-07)

Pull request 2, as designed, with one change: + and −, joined, share the
line between them, so that their targets reach 4 px beyond their outer
edges alone, 44 px wide and 40 px tall each to a finger, the antenna's
44 px square; a target reaching into its neighbour would take the
neighbour's taps. The map's foot keeps 48 px clear at the right with a
mouse, 56 px on a touch screen. The zoom's limits dim + and − by the zoom
aimed at, so that they dim as soon as a press aims at the limit. The
button to set the antenna still sends to Decode, until the settings move
into the map (pull request 3). The browser tests check the sizes, the
finger's targets and quick taps gathering; the glides' arithmetic, the
flick and when a recentring jumps are tested in Node, and reduce motion,
one check of a media query, is not driven by a test.

### The settings in the map (2026-12-07)

Pull request 3, as designed, with these choices:

- The page holds one map, which each tab with a map shows in turn, and
  so one card: `mapsettings.js` builds it once, `main.js` hands it the
  stream's antenna, background and refusals, as it did Decode's Map
  part, and `pane.js` hands it the plugin of the tab shown, whose name
  heads its first part, and hands the map the rings that it reads.
- Ring colour's swatches are a radio group of native radio buttons, the
  arrow keys moving among them, each named by its colour; 22 px with a
  mouse, 32 px on a touch screen.
- A plugin's `map.ID` keeps the fields that this interface does not
  know, after its own, as long as the text fits a preference (100
  characters); the three settings of pull request 6 will add theirs. The
  interface's `rings` and `ringColour` stay in its preferences, unchanged,
  for the maps without their own and for an older interface.
- Without a position, the antenna's button stays disabled, its name and
  tooltip saying "set its position in Map settings first".
- The card opens over the map's attribution at the top right while it
  shows; the background's notes, its custom server's and its file's, are
  Decode's of 2026-12-06, word for word, but for where they say the
  background is chosen.

The browser tests check the card's opening and closing, Escape after a
press on its text included, the window's shortcuts deaf to the keys
pressed in it, and the focus going back to the button, the
antenna's position typed in it reaching another interface, the
background chosen there, two maps' rings apart
and saved as each map's text, and a remote device's fields read-only;
`map.ID`'s reading and writing is tested in Node
(`tests/test_mapsettings.py`).

### The background, each plugin's (2026-12-07)

Pull request 4, as designed, with these choices:

- The plugins with a map are those whose `views` hold `map`, in the
  engine's order of its plugins: ADS-B's first, whose background the
  state's own fields and the saved `source` describe. A saved `maps`
  that names a plugin no longer shipped is left out; one whose source
  cannot be used, a custom one without a server for instance, sets the
  saved backgrounds aside as a whole, as an unreadable saved background
  did, which the log says without the address.
- A file is read again when a map that did not show it chooses it, as
  choosing it again did; a file given while no map shows it is kept
  unread until one does.
- In the card, Background heads the map's own part, with its note; the
  custom server's and the tile file's fields show under Every map while
  the map shown chooses them, as they showed under Decode's Background;
  the message of Use this server and Use this file stays beside them.
- The map draws the background of the plugin whose tab shows, and asks
  for its tiles again when another tab shows another background.

The engine's tests check each map's source, the file saved before read
as every map's, a plugin without a map refused, a remote device's
refusal, the report's line and the saved form; the server's, the tiles
of two backgrounds served together and the former one's refused once no
map shows it; the browser's, two maps, two backgrounds, the custom
server kept for both; the decoding of `maps` in Node.

### The satellite background (2026-12-07)

Pull request 5, as designed, with these findings and choices:

- Checked with the owner, on the owner's computer, on 2026-12-07: EOX's
  WMTS capabilities list `s2cloudless_3857`, "Sentinel-2 cloudless layer
  for 2016 by EOX - 3857", in JPEG, in the tile matrix sets `g` and
  `GoogleMapsCompatible`, its row before its column; the tile 0/0/0 of
  `https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless_3857/default/g/{z}/{y}/{x}.jpg`
  came by HTTPS, a 256-pixel JPEG. The capabilities name an `http://`
  template, which Radiolack does not keep.
- The attribution is the layer's own words in those capabilities,
  "EOxCloudless https://cloudless.eox.at by EOX IT Services GmbH
  (Contains modified Copernicus Sentinel data 2016)", which name 2016
  alone, where this design quoted "2016 & 2017".
- The map tiles state gives the satellite's zooms, 0 and 14, as it gives
  a tile file's: the interface enlarges its tiles past 14, as a file's
  past its deepest, and the tiles' route answers 404 past 14, so that
  no request leaves for a zoom that would show nothing finer.
- An older interface refuses a map tiles message that names
  `satellite`, keeping the background it drew; as the server serves the
  interface it read at start, only a page loaded before an upgrade meets
  it.

The tests check the template, its attribution and zooms, the report's
words and the saved form (`tests/test_tiles.py`), the tiles' route
through a stand-in server that replaces EOX's address, never EOX's
(`tests/test_server.py`), and the zooms' decoding in Node
(`tests/test_map.py`).

### Three more settings (2026-12-07)

Pull request 6, as designed, in the interface alone, with these choices:

- `map.ID` writes its five fields in order,
  `rings=auto;colour=blue;dim=strong;labels=name;tracks=full`, then the
  fields that this interface does not know; a map without its own text
  takes the interface's rings and colour of 2026-12-06 and the three
  settings' defaults.
- Labels' Names and altitudes offers each label two texts, the name
  with its altitude first, then the name alone: each label shows the
  first that covers no label placed before it, the selected entity's
  placed first (`map.js`, `labelsPlaced`). An entity without an altitude
  offers its name alone.
- Tracks keeps the plugin's whole tracks, as `keepTracks` did, and draws
  only the points of the length chosen, so that a longer choice shows
  them again at once.
- Dimming is greyed while the map shown has no tiles, Natural Earth's
  or a tile file that cannot be read.

The tests check the five fields' reading and writing, the tracks'
lengths and names (`tests/test_mapsettings.py`) and the labels' placing
(`tests/test_map.py`) in Node; the browser's, each map's three settings
apart and saved in its text, Dimming greyed over Natural Earth, and the
tracks named by each plugin's length.
