"""The plugins: the decoders that Radiolack ships, and the building blocks
they share (docs/design/plugins.md). ``core`` declares a plugin and runs
it beside its radio, ``host`` keeps a radio's plugins; ``mode_s`` finds
Mode S frames, ADS-B's decoding core, which ``adsb`` reads; ``afsk`` and
``ax25`` find AX.25's frames in 1200 bauds' AFSK, which ``aprs`` reads;
``satellites`` predicts the satellites' passes and Doppler, without
samples; ``sstv`` decodes SSTV's images, which ``sstvplugin`` gives.

``PLUGINS`` names the plugins that the engine offers, each a module whose
``PLUGIN`` declares it (``core.load_plugins``): ADS-B (``adsb``), the
first, APRS (``aprs``), the satellites (``satellites``) and SSTV
(``sstvplugin``).
"""

PLUGINS: tuple[str, ...] = ("radiolack.plugins.adsb", "radiolack.plugins.aprs", "radiolack.plugins.satellites",
                             "radiolack.plugins.sstvplugin")
