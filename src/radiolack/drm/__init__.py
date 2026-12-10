"""DRM's channel decoder (docs/design/later-milestones.md, section 6).

DRM30, the digital broadcasts below 30 MHz, as ETSI ES 201 980 lays them
out: `tables` holds the standard's tables, `layout` places the cells of a
frame, `coding` the convolutional code, its puncturing, the interleavers,
the energy dispersal and the CRCs, `mlc` the multilevel decoding with its
iterations, `fac`, `sdc` and `msc` the three channels, `ofdm` the
acquisition and tracking of the OFDM symbols, `channel` the channel's
estimate, and `receiver` puts them together on the VFO's channel at
48 kHz. Only the Viterbi decoder is compiled, in radiolack-drm's library
(`radiolack.drmlib`). Pull request 3 builds robustness mode B at 10 kHz
(spectrum occupancy 3), the cases that the spike received on the air;
pull requests 6a and 6b add robustness modes A, C and D at 10 kHz,
which no broadcast received here uses, checked on the test transmitter's
signals alone.
"""
