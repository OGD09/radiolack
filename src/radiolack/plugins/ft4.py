"""FT4's decoding (docs/design/plugins.md, FT8 and WSPR's FT4): a slot's
audio at 12 kS/s, a USB receiver's from its dial frequency, into the
messages that it carries.

FT4, as "The FT4 and FT8 Communication Protocols" (QEX, July and August
2020) describes it: 105 symbols of 48 ms, each one of 4 tones 20.833 Hz
apart, the first starting 0.5 s into each 7.5 s slot of UTC: a ramp
symbol, tone 0, at each end; four different Costas arrays of 4 symbols,
at symbols 1, 34, 67 and 100; and 87 data symbols of 2 bits each,
Gray-coded, carrying a codeword of FT8's (174, 91) code
(radiolack/plugins/ft8_ldpc.py), whose first 77 bits are the message
(radiolack/plugins/ft8_message.py) XORed with a pseudo-random sequence,
so that a CQ sends no long run of zeros, the CRC computed on them.

Ported from ft8_lib, MIT, by Kārlis Goba, at the commit that
radiolack/plugins/ft8.py names, whose notice
radiolack/plugins/ft8_ldpc.py keeps: ft8/constants.c's arrays, Gray
code and XOR sequence (``kFT4_Costas_pattern``, ``kFT4_Gray_map``,
``kFT4_XOR_sequence``), ft8/decode.c's ``ft4_sync_score``,
``ft4_extract_likelihood`` and ``ft4_extract_symbol``, the XOR undone
after the CRC; run by ft8.py's decoder on FT4's layout (``PROTOCOL``),
with what it changes from ft8_lib, and one change more: its waterfall
takes four steps a symbol and four bins a tone, where ft8_lib's demo and
FT8 take two, since the spike found its candidates' placing worth 1.5 dB
at 90% of the messages on the test modulator's signal, for little more
processor time.
"""

from __future__ import annotations

import numpy as np

from . import ft8

SYMBOL_SAMPLES = 576                   # 48 ms
TONE_HZ = ft8.RATE_HZ / SYMBOL_SAMPLES # 20.833 Hz
SLOT_S = 7.5
START_S = 0.5                          # the first symbol's start in its slot
SYMBOLS = 105
COSTAS = ((0, 1, 3, 2), (1, 0, 2, 3), (2, 3, 1, 0), (3, 2, 0, 1))
COSTAS_AT = (1, 34, 67, 100)
GRAY = (0, 1, 3, 2)                    # two bits' value to its tone
DATA_SYMBOLS = tuple(k + (5 if k < 29 else 9 if k < 58 else 13) for k in range(87))
XOR = (0x4A, 0x5E, 0x89, 0xB4, 0xB0, 0x8A, 0x79, 0x55, 0xBE, 0x28)    # the first 77 bits
SEARCH_S = 1.25                        # either side of the signals' start, within the slot's quiet

PROTOCOL = ft8.Protocol(
    "FT4", SYMBOL_SAMPLES, SYMBOLS, tuple(zip(COSTAS_AT, COSTAS)), DATA_SYMBOLS, GRAY,
    tuple(byte >> (7 - bit) & 1 for byte in XOR for bit in range(8))[:77], SEARCH_S,
    time_osr=4, freq_osr=4)
BIN_HZ = PROTOCOL.bin_hz               # a quarter of a tone


def audio_samples(search_s: float = SEARCH_S) -> int:
    """The samples of audio that a slot needs (``ft8.audio_samples``)."""
    return ft8.audio_samples(search_s, PROTOCOL)


def tones_of(bits: np.ndarray) -> tuple[int, ...]:
    """A codeword's 174 bits into FT4's 105 tones."""
    return ft8.symbols_of(bits, PROTOCOL)


class Decoder(ft8.Decoder):
    """Decodes FT4's slots, keeping the call signs heard by their hashes."""

    def __init__(self, hashes: ft8.Hashes | None = None, **options) -> None:
        super().__init__(hashes, protocol=PROTOCOL, **options)
