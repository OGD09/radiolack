"""The plugins: the decoders that Radiolack ships, and the building blocks
they share (docs/design/plugins.md). ``core`` declares a plugin and runs
it beside its radio, ``host`` keeps a radio's plugins; ``mode_s`` finds
Mode S frames, ADS-B's decoding core, which ``adsb`` reads; ``afsk`` and
``ax25`` find AX.25's frames in 1200 bauds' AFSK, which ``aprs`` reads;
``satellites`` predicts the satellites' passes and Doppler, without
samples; ``sstv`` decodes SSTV's images, which ``sstvplugin`` gives;
``pulses`` finds the ISM sensors' frames, with each family's protocols
(``ism_*``), which ``ism`` reads; ``gmsk`` and ``ais_link`` find AIS's
frames, whose messages ``ais_messages`` reads, which ``ais`` gives, and
``aivdm`` writes as NMEA sentences; ``pocsag`` finds POCSAG's pages, the
pagers' first protocol, and ``flex`` FLEX's messages, their second,
which ``pagers`` reads; ``ft8``, ``ft4`` and ``wspr`` decode FT8's,
FT4's and WSPR's messages, which ``ft8plugin`` reads; ``lora_phy`` and
``lora_coding`` find LoRa's frames, which ``lora`` reads; ``navtex`` finds
NAVTEX's messages, which ``navtexplugin`` reads; ``fax`` finds the weather
faxes' charts, which ``faxplugin`` gives; ``acars_link`` finds classic
ACARS's blocks, and ``vdl2_link`` those that VDL Mode 2 carries, whose
messages ``acars`` joins.

``PLUGINS`` names the plugins that the engine offers, each a module whose
``PLUGIN`` declares it (``core.load_plugins``): ADS-B (``adsb``), the
first, APRS (``aprs``), the satellites (``satellites``), SSTV
(``sstvplugin``), the ISM sensors (``ism``), AIS (``ais``), the
pagers (``pagers``), the first of private correspondence, Meteor-M
(``meteor``), FT8, FT4 and WSPR (``ft8plugin``), LoRa (``lora``),
NAVTEX (``navtexplugin``), the weather fax (``faxplugin``), and ACARS
(``acars``), of private correspondence too.
"""

PLUGINS: tuple[str, ...] = ("radiolack.plugins.adsb", "radiolack.plugins.aprs", "radiolack.plugins.satellites",
                             "radiolack.plugins.sstvplugin", "radiolack.plugins.ism", "radiolack.plugins.ais",
                             "radiolack.plugins.pagers", "radiolack.plugins.meteor",
                             "radiolack.plugins.ft8plugin", "radiolack.plugins.lora",
                             "radiolack.plugins.navtexplugin", "radiolack.plugins.faxplugin",
                             "radiolack.plugins.acars")
