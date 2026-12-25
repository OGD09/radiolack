"""POCSAG, the pagers' first protocol (docs/design/plugins.md, Pagers'
decoding): a channel's samples into the pages they carry, at 512, 1200
and 2400 bauds at once, in either polarity.

Written from Recommendation ITU-R M.584-2 (11/1997), Annex 1, Radiopaging
Code No. 1: a preamble of at least 576 bits of reversals (1.1), then
batches, each a synchronisation codeword and eight frames of two
codewords (1.2); a codeword of 32 bits sent most significant first, its
first bit a flag, 0 for an address and 1 for a message, then 20 bits,
ten check bits of a BCH (31,21) code whose generator is x^10 + x^9 +
x^8 + x^6 + x^5 + x^3 + 1, and a bit of even parity over the whole
codeword (1.3, 1.4); an address codeword's 18 bits the identity's most
significant, the frame it lies in its three least, then two function
bits (1.3.2); a message's codewords following its address, across
batches, until the next address or idle codeword (1.3.3, 1.3.4); its
content numeric, four bits a character from Table 3, or alphanumeric,
seven bits of International Alphabet No. 5 a character, each character's
first bit sent first (2.1, 2.2). Recommendation ITU-R M.539-3 (09/1994,
withdrawn in 2007), 4.3, gives the modulation: direct FSK, NRZ, a
negative shift for a binary 1, ±4.5 kHz in a 25 kHz channel, at 512 or
1200 bit/s; networks also send at 2400 bit/s, which neither names.

The channel's FM discriminator, the phase's step between samples, is
summed over each rate's bit (``CHANNEL_RATE_HZ`` makes each a whole
number of samples), so that the sum ending at each sample is a bit's
soft value at that timing. A synchronisation codeword is sought at every
sample, in both polarities, its 32 bits compared with their own mean,
which is the carrier's offset as the codeword holds as many ones as
zeros; found with ``SYNC_ERRORS`` bits wrong at most, at the timing that
correlates best among the samples of a bit that find it, it opens a
transmission when the preamble's reversals precede it, or when the next
batch's codeword follows it where it should while no other rate follows
a transmission, so that neither noise nor a transmission at another rate
opens one. Each batch is read at its codeword's timing, against its offset, and
the next codeword is sought where it should come, a quarter of a bit on
either side, with ``FOLLOW_ERRORS`` bits wrong at most; without it, the
transmission ends. The complement of a codeword is a codeword too, so
that only the synchronisation codeword tells the polarity. A codeword's
errors are corrected up to the receiver's ``corrections``, its parity
bit counted: one bit by default (``CORRECTIONS``), the owner's choice at
the pagers' spike over the two that its third rule allowed, so that a
codeword received four bits wrong is never taken for another
(docs/design/plugins.md, Pagers' spike's result); the code corrects two
(``MAX_CORRECTIONS``), which the measure tries. A page whose codewords
do not all pass, or that nothing ends, is dropped whole, never returned
in part, as is one longer than ``MESSAGE_WORDS_MAX``, a transmitter that
no longer stops, and a tone-only page whose address codeword took a
correction: nothing else vouches for it, and a codeword at random passes
once in 62 with a bit corrected. An address or idle codeword ends a
page, or the transmission's own end after a batch's last codeword, as
some transmitters send no idle codeword after a page that fills its
batch: the next synchronisation codeword missing, and the channel's
power, that of the batch and steady to the last bits, gone within
``END_RAMP_BITS`` and for the rest of that codeword (``_Rate.stops``). A
fade that hides as much of the channel takes longer to come: its page is
dropped.

The code does not tell samples lost: it is cyclic, so that half a
message's codewords, and nine addresses in ten, still pass when read a
bit late, and all of them when a whole number of codewords is missing,
their page's text then wrong, or its address. ``Receiver.restart`` tells
of samples missing before the next: the page being read is dropped, those
that had arrived whole kept, and the next batch or transmission found by
its synchronisation codeword.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

BAUDS = (512, 1200, 2400)
CHANNEL_RATE_HZ = 38_400.0      # 75, 32 and 16 samples a bit
CHANNEL_WIDTH_HZ = 17_000.0     # ±4.5 kHz and the bits' sidebands, up to 3.5 kHz off
CHANNEL_TRANSITION_HZ = 6_000.0     # nothing from 11.5 kHz, a channel 12.5 kHz away; steeper edges make pages up
SYNC = 0x7CD215D8
IDLE = 0x7A89C197
GENERATOR = 0b11101101001       # x^10 + x^9 + x^8 + x^6 + x^5 + x^3 + 1
CODEWORD_BITS = 32
BATCH_CODEWORDS = 16
BATCH_BITS = CODEWORD_BITS * (BATCH_CODEWORDS + 1)
PREAMBLE_CHECKED = 32           # the preamble's bits checked just before a codeword found alone
PREAMBLE_ERRORS = 3             # of them wrong at most
SYNC_ERRORS = 2                 # a synchronisation codeword found alone: bits wrong at most
FOLLOW_ERRORS = 4               # the next batch's, where it should come
MAX_CORRECTIONS = 2             # the code corrects two bits a codeword, its parity counted
CORRECTIONS = 1                 # the receiver's, the owner's choice at the spike
END_BITS = 4                    # the bits over which the channel's power is averaged around a transmission's end
END_RAMP_BITS = 4               # what a transmitter takes to stop at most
END_SHARE = 0.5                 # what stays of its power once it has stopped, the noise's, at most
END_LEVEL = 0.25                # its last codeword's power at least, beside its batch's: less is a fade
MESSAGE_WORDS_MAX = 2_000       # a page's codewords: 10,000 digits or 5,714 characters, 28 s at 2400 bauds
CHUNK = 4_096                   # samples taken at a time: each rate keeps two batches and more
NUMERIC = "0123456789.U -]["    # Table 3, by character value; the spare one (1010) shown as a dot
FILL = frozenset({0x00, 0x03, 0x04})    # Null, End of Text and End of Transmission, which end a message


def _bits(value: int, width: int = CODEWORD_BITS) -> np.ndarray:
    return np.array([(value >> (width - 1 - index)) & 1 for index in range(width)], np.int8)


SYNC_BITS = _bits(SYNC)
SYNC_SIGNS = (2 * SYNC_BITS - 1).astype(np.float64)
REVERSALS = (np.arange(PREAMBLE_CHECKED) % 2).astype(np.int8)  # 0101..., and its opposite


def _syndrome_tables() -> list[list[int]]:
    """The syndrome of each byte of a 31-bit word, by the byte's place: a
    word's syndrome is the exclusive or of its bytes'."""
    def remainder(value: int) -> int:
        for bit in range(30, 9, -1):
            if value >> bit & 1:
                value ^= GENERATOR << (bit - 10)
        return value
    return [[remainder(byte << (8 * place)) for byte in range(256)] for place in range(4)]


_SYNDROMES = _syndrome_tables()


def syndrome(word31: int) -> int:
    """The BCH code's syndrome of a codeword's first 31 bits: 0 for a
    codeword."""
    tables = _SYNDROMES
    return (tables[0][word31 & 0xFF] ^ tables[1][word31 >> 8 & 0xFF] ^ tables[2][word31 >> 16 & 0xFF]
            ^ tables[3][word31 >> 24 & 0x7F])


def _errors_by_syndrome() -> dict[int, int]:
    """The errors of one or two bits among a codeword's first 31, by their
    syndrome, which the code's distance of 5 makes unique."""
    table = {}
    for first in range(31):
        table[syndrome(1 << first)] = 1 << first
        for second in range(first):
            table[syndrome(1 << first | 1 << second)] = 1 << first | 1 << second
    return table


_ERRORS = _errors_by_syndrome()


def correct(word: int, most: int = MAX_CORRECTIONS) -> tuple[int, int] | None:
    """``word``, a 32-bit codeword as received, corrected, and the bits
    corrected, its parity bit counted: None when it needs more than
    ``most``, or more than the code corrects. Three bits wrong are never
    taken for another codeword, the parity bit making the code's distance
    6."""
    errors = 0
    found = syndrome(word >> 1)
    if found:
        errors = _ERRORS.get(found, -1)
        if errors < 0:
            return None
    fixed = word ^ errors << 1
    count = bin(errors).count("1")
    if bin(fixed).count("1") % 2:
        fixed ^= 1
        count += 1
    if count > min(most, MAX_CORRECTIONS):
        return None
    return fixed, count


_REVERSED = tuple(int(f"{value:04b}"[::-1], 2) for value in range(16))


def numeric(words: tuple[int, ...]) -> str:
    """A numeric page's characters, five in each 20-bit word, each
    character's first bit its least significant; the spaces that fill its
    end left out."""
    return "".join(NUMERIC[_REVERSED[word >> shift & 0xF]] for word in words
                   for shift in (16, 12, 8, 4, 0)).rstrip(" ")


def alphanumeric(words: tuple[int, ...]) -> str:
    """An alphanumeric page's characters, seven bits each across the
    words, each character's first bit its least significant; the fill
    characters at its end left out, and the bits left over, which make no
    whole character."""
    bits = "".join(f"{word:020b}" for word in words)
    codes = [int(bits[start:start + 7][::-1], 2) for start in range(0, len(bits) - 6, 7)]
    while codes and codes[-1] in FILL:
        codes.pop()
    return "".join(map(chr, codes))


@dataclass(frozen=True)
class Page:
    """A page that passed its checks: when its address codeword began,
    in seconds from the stream's start, its rate and polarity, its 21-bit
    address and function, its message's 20-bit words (none for a
    tone-only page), and the bits corrected among its codewords."""

    time_s: float
    baud: int
    inverted: bool
    address: int
    function: int
    words: tuple[int, ...]
    corrected: int = 0

    @property
    def tone_only(self) -> bool:
        return not self.words


@dataclass
class _Open:
    """A page being read: its address codeword's first sample and
    content, its words so far, the bits corrected, and whether a codeword
    failed."""

    start: int
    address: int
    function: int
    corrected: int
    words: list[int] = field(default_factory=list)
    failed: bool = False


class _Power:
    """The channel's power at the latest ``keep`` samples, which every rate
    reads."""

    def __init__(self, keep: int) -> None:
        self.keep = keep
        self.base = 0                               # the first sample kept
        self.samples = np.zeros(0)

    def restart(self, first: int) -> None:
        """Forget the samples kept; the next one is sample ``first``."""
        self.base = first
        self.samples = np.zeros(0)

    def extend(self, samples: np.ndarray) -> None:
        power = samples.real.astype(np.float64) ** 2 + samples.imag.astype(np.float64) ** 2
        joined = np.concatenate((self.samples, power))
        self.base += max(0, len(joined) - self.keep)
        self.samples = joined[-self.keep:]

    def mean(self, first: int, count: int, length: int) -> np.ndarray:
        """The mean power of each of ``count`` stretches of ``length``
        samples from sample ``first``."""
        index = first - self.base
        return self.samples[index:index + count * length].reshape(count, length).mean(axis=1)


class _Rate:
    """One rate's search and transmissions, on the discriminator's
    samples. A codeword "starts" at the sample where its first bit's sum
    ends."""

    def __init__(self, baud: int, rate_hz: float, corrections: int, rates: list[_Rate], power: _Power) -> None:
        self.baud = baud
        self.rate_hz = rate_hz
        self.n = round(rate_hz / baud)
        self.corrections = corrections
        self.rates = rates                          # every rate's, this one's included
        self.power = power
        self.window = max(2, self.n // 4)           # where the next batch's codeword is sought
        self.keep = (2 * BATCH_BITS + 2 * PREAMBLE_CHECKED) * self.n + 2 * self.window
        self.sums = np.zeros(0)                     # each sample's bit sum, from ``base`` on
        self.base = 0
        self.tail = np.zeros(self.n - 1)            # the discriminator's last samples, for the next sums
        self.searched = 0                           # the next sample where a codeword may start
        self.track: tuple[int, bool, float] | None = None   # a transmission's next batch: its start, polarity, offset
        self.tentative: list[tuple[int, bool]] = []         # codewords found alone, waiting for the next
        self.open: _Open | None = None
        self.candidates = 0                         # synchronisation codewords found by the search, for the measure
        self.opened = 0                             # transmissions opened

    def restart(self, last: int) -> list[Page]:
        """The pages that the codewords arrived up to sample ``last``
        complete; then forget the samples kept, the transmission followed
        and the page being read, which the next samples do not follow."""
        pages: list[Page] = []
        if self.track is not None:
            sync, inverted, offset = self.track
            arrived = (last - sync - (CODEWORD_BITS - 1) * self.n) // (CODEWORD_BITS * self.n)
            self.read_batch(sync, inverted, offset, min(max(0, arrived), BATCH_CODEWORDS), pages)
        self.sums = np.zeros(0)
        self.tail = np.zeros(self.n - 1)
        self.track = self.open = None
        self.tentative.clear()
        return pages

    # The samples kept.

    def extend(self, steps: np.ndarray, first: int) -> int:
        """Add the bit sums that end at each of ``steps``, the first of
        which is sample ``first``; the last sample's index."""
        joined = np.concatenate((self.tail, steps))
        totals = np.concatenate(([0.0], np.cumsum(joined, dtype=np.float64)))
        sums = totals[self.n:] - totals[:-self.n]
        self.tail = joined[len(joined) - (self.n - 1):]
        if not len(self.sums):
            self.base = first
        self.sums = np.concatenate((self.sums, sums))
        drop = len(self.sums) - self.keep
        if drop > 0:
            self.sums = self.sums[drop:]
            self.base += drop
        return first + len(steps) - 1

    def values(self, start: int, count: int) -> np.ndarray:
        """``count`` bits' sums, one bit apart, the first ending at sample
        ``start``."""
        index = start - self.base
        return self.sums[index:index + (count - 1) * self.n + 1:self.n]

    def rows(self, first: int, count: int) -> np.ndarray:
        """For each of ``count`` samples from ``first``, the sums of the
        codeword's bits that start there."""
        view = self.sums[first - self.base:]
        stride = view.strides[0]
        return np.lib.stride_tricks.as_strided(view, (count, CODEWORD_BITS), (stride, self.n * stride),
                                               writeable=False)

    # The synchronisation codeword.

    def sync_errors(self, first: int, count: int) -> tuple[np.ndarray, np.ndarray]:
        """For each of ``count`` samples from ``first``, the bits wrong if
        a synchronisation codeword starts there as sent, 32 minus those as
        inverted, and how well its sums correlate with it, negative when
        inverted."""
        rows = self.rows(first, count)
        soft = rows.mean(axis=1, keepdims=True) - rows    # a binary 1 is a negative shift
        wrong = np.count_nonzero((soft > 0) != SYNC_BITS, axis=1)
        return wrong, soft @ SYNC_SIGNS

    def best(self, low: int, high: int, inverted: bool) -> tuple[int, int]:
        """The codeword's start between samples ``low`` and ``high`` with
        the fewest bits wrong in ``inverted``'s polarity, the best
        correlated among them, and those bits."""
        wrong, correlation = self.sync_errors(low, high - low + 1)
        if inverted:
            wrong, correlation = CODEWORD_BITS - wrong, -correlation
        fewest = wrong.min()
        candidates = np.flatnonzero(wrong == fewest)
        return low + int(candidates[np.argmax(correlation[candidates])]), int(fewest)

    def preamble(self, start: int) -> bool:
        """Whether the preamble's reversals end where a codeword starts at
        sample ``start``."""
        first = start - PREAMBLE_CHECKED * self.n
        if first < self.base:
            return False
        values = self.values(first, PREAMBLE_CHECKED)
        wrong = int(np.count_nonzero((values.mean() - values > 0) != REVERSALS))
        return min(wrong, PREAMBLE_CHECKED - wrong) <= PREAMBLE_ERRORS

    def offset(self, start: int) -> float:
        return float(self.values(start, CODEWORD_BITS).mean())

    # The search and the transmissions.

    def process(self, steps: np.ndarray, first: int) -> list[Page]:
        last = self.extend(steps, first)
        pages: list[Page] = []
        self.searched = max(self.searched, self.base)
        while True:
            if self.track is not None:
                if not self.follow(last, pages):
                    return pages
            elif not self.confirm(last):
                self.search(last)
                if self.track is None:
                    return pages

    def search(self, last: int) -> None:
        """Seek the synchronisation codeword from ``searched`` up to the
        last sample that a bit's samples follow: the first found opens a
        transmission when the preamble precedes it, and waits for the next
        batch's otherwise."""
        n = self.n
        high = last - CODEWORD_BITS * n
        first = self.searched
        if high < first:
            return
        wrong, correlation = self.sync_errors(first, high + n - first)
        near = np.minimum(wrong, CODEWORD_BITS - wrong) <= SYNC_ERRORS
        skip = 0
        for index in np.flatnonzero(near[:high - first + 1]).tolist():
            if index < skip:
                continue
            # The codeword's timing among the samples of a bit that find it, and its polarity there.
            span = index + np.flatnonzero(near[index:index + n])
            chosen = int(span[np.argmax(np.abs(correlation[span]))])
            skip = index + n
            sync, inverted = first + chosen, bool(correlation[chosen] < 0)
            self.candidates += 1
            if self.preamble(sync):
                self.open_track(sync, inverted)
                self.searched = first + skip
                return
            self.tentative.append((sync, inverted))
        self.searched = max(high + 1, first + skip)

    def confirm(self, last: int) -> bool:
        """A codeword found alone opens a transmission when the next
        batch's follows it, found as strictly, and no other rate follows
        one: True when one opens."""
        while self.tentative:
            sync, inverted = self.tentative[0]
            following = sync + BATCH_BITS * self.n
            if following + self.window + (CODEWORD_BITS - 1) * self.n > last:
                return False
            self.tentative.pop(0)
            if sync < self.base or self.others_follow():
                continue
            if self.best(following - self.window, following + self.window, inverted)[1] <= SYNC_ERRORS:
                self.open_track(sync, inverted)
                return True
        return False

    def others_follow(self) -> bool:
        """Whether another rate follows a transmission. A channel carries
        one at a time, and a transmission at twice a rate comes within a
        few bits of its synchronisation codeword, each of its bits the sum
        of two whose difference leaves it to the noise, again a batch later
        (docs/design/plugins.md, Pagers' spike's result)."""
        return any(other.track is not None for other in self.rates if other is not self)

    def open_track(self, sync: int, inverted: bool) -> None:
        self.track = (sync, inverted, self.offset(sync))
        self.tentative.clear()
        self.opened += 1

    def follow(self, last: int, pages: list[Page]) -> bool:
        """Read the transmission's next batch once its samples and the
        next codeword's have arrived, and find that codeword: False when
        they have not arrived yet."""
        assert self.track is not None
        sync, inverted, offset = self.track
        following = sync + BATCH_BITS * self.n
        if following + self.window + (CODEWORD_BITS - 1) * self.n > last:
            return False
        self.read_batch(sync, inverted, offset, BATCH_CODEWORDS, pages)
        found, wrong = self.best(following - self.window, following + self.window, inverted)
        if wrong <= FOLLOW_ERRORS:
            self.track = (found, inverted, self.offset(found))
        else:
            if self.stops(following):
                self.close(inverted, pages)     # the transmission's end ended it
            self.track = None
            self.open = None                    # no codeword ended it
            self.searched = max(self.searched, following)
        return True

    def stops(self, following: int) -> bool:
        """Whether the transmission stopped where its next batch's
        synchronisation codeword would start, at sample ``following``: its
        last codeword as strong as its batch (``END_LEVEL``), its power
        steady to its last bits, then gone within ``END_RAMP_BITS`` and for
        the rest of that codeword. A fade as long takes longer to come."""
        edge = following - (self.n - 1)
        batch = self.power.mean(edge - BATCH_BITS * self.n, 1, BATCH_BITS * self.n)[0]
        level = self.power.mean(edge - CODEWORD_BITS * self.n, 1, CODEWORD_BITS * self.n)[0]
        length = END_BITS * self.n
        before = self.power.mean(edge - length, 1, length)[0]
        after = self.power.mean(edge + END_RAMP_BITS * self.n, (CODEWORD_BITS - END_RAMP_BITS) // END_BITS, length)
        return bool(level > END_LEVEL * batch and before > END_SHARE * level and after.max() < END_SHARE * level)

    def read_batch(self, sync: int, inverted: bool, offset: float, count: int, pages: list[Page]) -> None:
        """Read the first ``count`` codewords after the synchronisation
        codeword that starts at sample ``sync``."""
        values = self.values(sync + CODEWORD_BITS * self.n, count * CODEWORD_BITS)
        bits = (offset - values < 0) if inverted else (offset - values > 0)
        words = np.packbits(bits.reshape(count, CODEWORD_BITS), axis=1).view(">u4").reshape(-1)
        for place, received in enumerate(words.tolist()):
            start = sync + (place + 1) * CODEWORD_BITS * self.n - (self.n - 1)
            self.codeword(received, place // 2, start, inverted, pages)

    def codeword(self, received: int, frame: int, start: int, inverted: bool, pages: list[Page]) -> None:
        corrected = correct(received, self.corrections)
        if corrected is None:
            if self.open is not None:
                self.open.failed = True
            return
        word, count = corrected
        if word == IDLE or not word >> 31:
            self.close(inverted, pages)
            if word != IDLE:
                self.open = _Open(start, (word >> 13 & 0x3FFFF) << 3 | frame, word >> 11 & 0x3, count)
            return
        if self.open is not None:
            if len(self.open.words) == MESSAGE_WORDS_MAX:
                self.open.failed = True
                return
            self.open.words.append(word >> 11 & 0xFFFFF)
            self.open.corrected += count

    def close(self, inverted: bool, pages: list[Page]) -> None:
        page, self.open = self.open, None
        # A tone-only page has its address codeword alone to vouch for it: received without a correction.
        if page is not None and not page.failed and (page.words or not page.corrected):
            pages.append(Page(page.start / self.rate_hz, self.baud, inverted, page.address, page.function,
                              tuple(page.words), page.corrected))


class Receiver:
    """POCSAG's pages from a channel's samples at ``rate_hz``, at every
    rate of ``BAUDS`` at once, each codeword corrected up to
    ``corrections`` bits."""

    def __init__(self, rate_hz: float = CHANNEL_RATE_HZ, corrections: int = CORRECTIONS) -> None:
        if any(rate_hz % baud for baud in BAUDS):
            raise ValueError(f"{rate_hz:g} Hz is not a whole number of samples a bit at every rate")
        if corrections not in range(MAX_CORRECTIONS + 1):
            raise ValueError(f"the code corrects 0 to {MAX_CORRECTIONS} bits, not {corrections}")
        self.rate_hz = rate_hz
        self._rates: list[_Rate] = []
        self._power = _Power(0)
        for baud in BAUDS:
            self._rates.append(_Rate(baud, rate_hz, corrections, self._rates, self._power))
        self._power.keep = max(each.keep for each in self._rates)
        self._latest = np.complex64(0)
        self._count = 0

    @property
    def read_s(self) -> float:
        """The stream's length so far, in seconds, on which its pages'
        times are counted, the samples missing included."""
        return self._count / self.rate_hz

    @property
    def candidates(self) -> int:
        """Synchronisation codewords found by the search so far, every
        rate together, for the measure."""
        return sum(each.candidates for each in self._rates)

    @property
    def opened(self) -> int:
        """Transmissions opened so far, every rate together."""
        return sum(each.opened for each in self._rates)

    def restart(self, missing: int) -> list[Page]:
        """``missing`` samples were lost before the next ones: the pages
        that had arrived whole, then begin again after the loss (module
        docstring)."""
        pages = [page for each in self._rates for page in each.restart(self._count - 1)]
        self._count += missing
        self._power.restart(self._count)
        self._latest = np.complex64(0)
        return pages

    def process(self, samples: np.ndarray) -> list[Page]:
        """The pages that ``samples`` complete, continuing the previous
        ones, in time order."""
        samples = np.asarray(samples, np.complex64)
        pages: list[Page] = []
        for start in range(0, len(samples), CHUNK):
            pages += self._chunk(samples[start:start + CHUNK])
        return sorted(pages, key=lambda page: page.time_s)

    def _chunk(self, samples: np.ndarray) -> list[Page]:
        previous = np.concatenate(([self._latest], samples[:-1]))
        self._latest = samples[-1]
        steps = np.angle(samples * np.conj(previous)).astype(np.float64)
        self._power.extend(samples)
        first, self._count = self._count, self._count + len(samples)
        return [page for each in self._rates for page in each.process(steps, first)]
