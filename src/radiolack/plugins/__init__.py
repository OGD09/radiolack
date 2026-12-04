"""The plugins: the decoders that Radiolack ships, and the building blocks
they share (docs/design/plugins.md). ``core`` declares a plugin and runs
it beside its radio, ``host`` keeps a radio's plugins; ``mode_s`` finds
Mode S frames, ADS-B's decoding core, which ``adsb`` reads.

``PLUGINS`` names the plugins that the engine offers, each a module whose
``PLUGIN`` declares it (``core.load_plugins``): ADS-B (``adsb``), the
first.
"""

PLUGINS: tuple[str, ...] = ("radiolack.plugins.adsb",)
