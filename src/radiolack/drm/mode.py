"""The VFO's DRM mode (docs/design/later-milestones.md, section 6, pull
request 5): the channel at 48 kHz into audio at 32 kHz, and the state.

The channel decoder and the audio take a few percent of a core, in bursts:
the receiver hands over a superframe's three multiplex frames at once,
every 1.2 s. They run in a thread of their own, behind a queue of a few
seconds, so that the radio's blocks never wait for them. The audio comes
out in those bursts, at the codec's rate, 12, 24 or 48 kHz, mixed to mono
as WFM's is, the owner's choice of 2026-12-10, and brought to 32 kHz; a
pacer then hands it out as the channel's samples come in, after holding
more than a superframe's worth, so that the interface receives a steady
stream, as in the other modes. The pacer follows the transmitter's clock
against the receiver's by dropping what grows beyond its margin and by
holding again once it runs dry.

The decoder plays the multiplex's first audio service unless an
interface chooses another (pull request 6e, the owner's choice of
2026-12-10), the audio held for the previous one dropped. The decoder
starts again whenever the VFO moves, as another station may lie there,
and the choice goes with it. The state names the channel that the decoder reads, which the
VFO's filter follows: 10 kHz around the VFO while it searches, then the
spectrum occupancy that the signal announces, the owner's choice of
2026-12-10. Without the radiolack-drm package, the state says so and
nothing decodes.

Pull request 7a adds the data applications: the state names those that
the SDC announces, and the decoder keeps the pages of each Journaline
service (journaline.py), which `page` gives the interface that asks,
until the decoder starts again. Pull request 7b adds each slideshow
service's image shown (mot.py), which `slide` gives likewise.
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable
from typing import Any

import numpy as np

from .. import drmlib
from ..dsp import FftFilter, lowpass
from . import coding
from .audio import AudioDecoder, playing
from .journaline import USER_TYPE as JOURNALINE, Journaline
from .mot import USER_TYPE as SLIDESHOW, Slideshow
from .packets import DataStreams
from .receiver import OCCUPANCY, Receiver
from .sdc import Application
from .tables import FS, OCCUPANCY_BANDS_HZ

log = logging.getLogger(__name__)

AUDIO_RATE_HZ = 32_000
"""The mode's audio rate, as WFM's."""

QUEUE_S = 4.0
"""The channel's samples that may wait for the decoder's thread; beyond, a
block is left out, which the receiver finds again as samples lost."""

PREFILL_S = 1.6
"""The audio held before it plays, and again after it ran dry: a
superframe's 1.2 s, which comes at once, and some room."""

MARGIN_S = 1.2 + 0.8
"""What the pacer may hold beyond PREFILL_S before it drops the oldest:
a superframe, and the drift of a long listening."""

UPSAMPLED_HZ = 96_000
"""Every codec rate goes up to this rate, then down by 3 to 32 kHz."""

TRANSITION_HZ = 1_000.0


APPLICATIONS = {(1, SLIDESHOW): "Slideshow", (1, 0x003): "Broadcast website", (1, 0x004): "TPEG",
                (1, 0x007): "Service and programme information", (1, 0x00D): "Filecasting",
                (1, JOURNALINE): "Journaline", (0, 0x0000): "Traffic messages (TMC)"}
"""The data applications named, by domain and type (TS 101 756, table 16,
and TS 101 968, table 3)."""


def application_name(application: Application) -> str:
    return APPLICATIONS.get((application.domain, application.user_type), "Data application")


def _follows(application: Application, user_type: int) -> bool:
    return application.domain == 1 and application.user_type == user_type and application.packet_mode \
        and application.data_units


def is_journaline(application: Application) -> bool:
    return _follows(application, JOURNALINE)


def is_slideshow(application: Application) -> bool:
    return _follows(application, SLIDESHOW)


class Resampler:
    """Mono audio from a codec's rate to 32 kHz: zeros put between the
    samples up to 96 kHz, a low-pass below both Nyquist frequencies, then
    one sample in three."""

    def __init__(self, rate_hz: int):
        if UPSAMPLED_HZ % rate_hz or rate_hz > UPSAMPLED_HZ:
            raise ValueError(f"cannot bring {rate_hz} Hz to {AUDIO_RATE_HZ} Hz")
        self.rate_hz = rate_hz
        self._factor = UPSAMPLED_HZ // rate_hz
        cutoff = min(rate_hz, AUDIO_RATE_HZ) / 2 - TRANSITION_HZ / 2
        taps = lowpass(cutoff, TRANSITION_HZ, UPSAMPLED_HZ, 70.0) * self._factor
        self._filter = FftFilter(taps, UPSAMPLED_HZ, down=UPSAMPLED_HZ // AUDIO_RATE_HZ)

    def process(self, samples: np.ndarray) -> np.ndarray:
        upsampled = np.zeros(len(samples) * self._factor, np.complex64)
        upsampled[::self._factor] = samples
        return self._filter.process(upsampled).real.astype(np.float32)


class Pacer:
    """Hands audio out at the rate the channel's samples come in."""

    def __init__(self) -> None:
        self._held = np.zeros(0, np.float32)
        self._playing = False
        self._owed = 0.0            # audio samples due, beyond those handed out

    def reset(self) -> None:
        self._held = np.zeros(0, np.float32)
        self._playing = False
        self._owed = 0.0

    def add(self, audio: np.ndarray) -> None:
        self._held = np.concatenate((self._held, audio))
        limit = round((PREFILL_S + MARGIN_S) * AUDIO_RATE_HZ)
        if len(self._held) > limit:
            self._held = self._held[len(self._held) - round(PREFILL_S * AUDIO_RATE_HZ):]

    def take(self, seconds: float) -> np.ndarray:
        """The audio for ``seconds`` of the channel: none while it holds
        less than PREFILL_S, then as much as is due, whatever is held once
        it runs dry, before holding again."""
        if not self._playing:
            if len(self._held) < PREFILL_S * AUDIO_RATE_HZ:
                return np.zeros(0, np.float32)
            self._playing, self._owed = True, 0.0
        self._owed += seconds * AUDIO_RATE_HZ
        count = int(self._owed)
        self._owed -= count
        out, self._held = self._held[:count], self._held[count:]
        if len(out) < count:
            self._playing = False
        return out


def _describe(receiver: Receiver | None, audio: AudioDecoder | None, why: str | None,
              sounding: bool, chosen: int | None = None,
              journalines: dict[int, Journaline] | None = None,
              slideshows: dict[int, Slideshow] | None = None) -> dict[str, Any]:
    """The state that interfaces show (docs/design/protocol.md, the
    demodulation state's ``drm``), the audio service ``chosen`` playing
    when the SDC names it, the pages kept of each Journaline service and
    the image that each slideshow shows."""
    if receiver is None:
        return {"state": "unavailable", "why": why, "snr_db": None, "frames_lost": 0, "incomplete": False,
                "label": None, "text": None, "coding": None, "sbr": None, "audio_mode": None, "playing": False,
                "passband_hz": list(OCCUPANCY_BANDS_HZ[OCCUPANCY]), "services": [], "service": None,
                "applications": [], "journaline": [], "slideshow": []}
    status = receiver.status
    entity = None
    service = None
    if status.sdc is not None and status.sdc.audio:
        service = playing(status.sdc, chosen)
        entity = status.sdc.audio[service]
        label = status.labels.get(service)
    else:
        label = status.labels.get(min(status.labels)) if status.labels else None
    services = [{"id": short_id, "label": status.labels.get(short_id)}
                for short_id in sorted(status.sdc.audio)] if status.sdc is not None else []
    audio_status = audio.status if audio is not None else None
    synchronised = status.state == "synchronised"
    if why is None:
        why = status.unsupported if status.state == "unsupported" else None
    if why is None and synchronised and audio_status is not None:
        why = audio_status.unsupported
    modes = {0: "mono", 1: "parametric stereo", 2: "stereo"}
    applications = [{"service": application.short_id, "name": application_name(application),
                     "label": status.labels.get(application.short_id)}
                    for application in status.sdc.applications] if status.sdc is not None and synchronised else []
    journaline = [{"service": short_id, "label": status.labels.get(short_id), "entry": kept.entry,
                   "objects": len(kept), "revision": kept.revision}
                  for short_id, kept in sorted((journalines or {}).items()) if len(kept)] if synchronised else []
    slideshow = [{"service": short_id, "label": status.labels.get(short_id),
                  "id": shown.count if shown.shown is not None else None,
                  "kind": shown.shown.kind if shown.shown is not None else None, "refused": shown.refused}
                 for short_id, shown in sorted((slideshows or {}).items())
                 if shown.shown is not None or shown.refused] if synchronised else []
    return {"state": status.state, "why": why,
            "snr_db": round(status.snr_db) if synchronised and status.snr_db is not None else None,
            "frames_lost": status.frames_lost, "incomplete": bool(status.incomplete),
            "label": label if synchronised else None,
            "text": audio_status.text if synchronised and audio_status is not None else None,
            "coding": audio_status.coding if synchronised and audio_status is not None else None,
            "sbr": entity.sbr if synchronised and entity is not None and entity.coding == 0 else None,
            "audio_mode": modes.get(entity.mode) if synchronised and entity is not None else None,
            "playing": sounding, "passband_hz": list(OCCUPANCY_BANDS_HZ[status.occupancy]),
            "services": services if synchronised else [], "service": service if synchronised else None,
            "applications": applications, "journaline": journaline, "slideshow": slideshow}


class DrmMode:
    """The DRM mode of one VFO: ``process`` takes the channel at 48 kHz
    block after block and gives the audio due; ``describe`` its state."""

    def __init__(self, load: Callable[[], drmlib.Component] = drmlib.load,
                 audio: Callable[[], AudioDecoder] = AudioDecoder):
        self._audio_factory = audio
        self._queue: queue.Queue[np.ndarray | None] = queue.Queue()
        self._waiting = 0               # samples in the queue
        self._lock = threading.Lock()   # the samples waiting, the audio decoded and the state
        self._decoded: list[np.ndarray] = []
        self._restart = False
        self._chosen: int | None = None     # the audio service chosen, by its short id; None for the first
        self._generation = 0                # the choices made, so that audio decoded for an older one goes
        self._pacer = Pacer()
        self._journalines: dict[int, Journaline] = {}   # the Journaline services, by short id
        self._slideshows: dict[int, tuple[Application, Slideshow]] = {}   # the slideshows, by short id
        self._closed = False
        self.dropped = 0
        """Blocks left out since the start, the decoder's thread behind."""
        try:
            self._viterbi: coding.Viterbi | None = coding.Viterbi(load().library)
            self._state = _describe(Receiver(self._viterbi), None, None, False)
        except drmlib.Unavailable as error:
            self._viterbi = None
            self._state = _describe(None, None, str(error), False)
            return
        self._thread = threading.Thread(target=self._run, name="drm", daemon=True)
        self._thread.start()

    def describe(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._state)

    def choose(self, service: int | None) -> None:
        """Play the audio service whose short id is ``service``, or the
        first, None, from the next multiplex frame; the audio held for the
        one that played goes. The state shows the choice at once."""
        if self._viterbi is None:
            return
        with self._lock:
            if service == self._chosen:
                return
            self._chosen = service
            self._generation += 1
            self._decoded.clear()
            listed = {entry["id"]: entry["label"] for entry in self._state["services"]}
            if self._state["services"]:
                shown = service if service in listed else min(listed)
                self._state = {**self._state, "service": shown, "label": listed[shown], "text": None}
        self._pacer.reset()

    def page(self, service: int, object_id: int) -> dict[str, Any] | None:
        """The Journaline page ``object_id`` of the service whose short id
        is ``service``, as journaline.Journaline.page gives it, or None
        when it has not come."""
        with self._lock:
            kept = self._journalines.get(service)
            return kept.page(object_id, time.time()) if kept is not None else None

    def slide(self, service: int) -> dict[str, Any] | None:
        """The image that the slideshow of the service whose short id is
        ``service`` shows, ``{"id", "kind", "data"}``, its bytes as they
        came, or None when it shows none."""
        with self._lock:
            kept = self._slideshows.get(service)
            if kept is None or kept[1].shown is None:
                return None
            return {"id": kept[1].count, "kind": kept[1].shown.kind, "data": kept[1].shown.data}

    def restart(self) -> None:
        """Another station, maybe: the decoder starts again, its audio and
        the service chosen dropped."""
        if self._viterbi is None:
            return
        with self._lock:
            self._restart = True
            self._chosen = None
            self._generation += 1
            self._decoded.clear()
            self._journalines = {}
            self._slideshows = {}
            # The filter searches on OCCUPANCY's channel again at once.
            self._state = {**self._state, "passband_hz": list(OCCUPANCY_BANDS_HZ[OCCUPANCY])}
        self._pacer.reset()

    def close(self) -> None:
        if not self._closed and self._viterbi is not None:
            self._queue.put(None)
        self._closed = True

    def process(self, channel: np.ndarray) -> np.ndarray:
        """The channel's next samples, at 48 kHz; the mono audio due, at
        32 kHz, perhaps none."""
        if self._viterbi is None or self._closed:
            return np.zeros(0, np.float32)
        with self._lock:
            behind = self._waiting + len(channel) > QUEUE_S * FS
            if not behind:
                self._waiting += len(channel)
            decoded, self._decoded = self._decoded, []
        if behind:
            self.dropped += 1
        else:
            self._queue.put(np.asarray(channel, np.complex64).copy())
        for audio in decoded:
            self._pacer.add(audio)
        out = self._pacer.take(len(channel) / FS)
        if self._state["playing"] != (len(out) > 0):
            with self._lock:
                self._state = {**self._state, "playing": len(out) > 0}
        return out

    def _take_data(self, groups, sdc) -> None:
        """Keep the Journaline objects and the slideshows' images that a
        multiplex frame's data groups carry, a service's starting again
        when its signalling changes."""
        if sdc is None:
            return
        now = time.time()
        with self._lock:
            if self._restart:
                return
            for application in sdc.applications:
                if is_journaline(application):
                    kept = self._journalines.get(application.short_id)
                    if kept is None or kept.signalling != application.data:
                        self._journalines[application.short_id] = Journaline(application.data)
                elif is_slideshow(application):
                    shown = self._slideshows.get(application.short_id)
                    if shown is None or shown[0] != application:
                        self._slideshows[application.short_id] = (application, Slideshow())
            for application, group in groups:
                if is_journaline(application):
                    kept = self._journalines.get(application.short_id)
                    if kept is not None:
                        kept.take(group, now)
                elif is_slideshow(application):
                    shown = self._slideshows.get(application.short_id)
                    if shown is not None:
                        shown[1].take(group, now)
            for _, show in self._slideshows.values():
                show.tick(now)      # an image whose TriggerTime comes, or whose ExpireTime passes

    def _run(self) -> None:
        assert self._viterbi is not None
        receiver = Receiver(self._viterbi)
        audio = self._audio_factory()
        resampler: Resampler | None = None
        data = DataStreams()
        lost = 0
        try:
            while True:
                samples = self._queue.get()
                if samples is None:
                    return
                with self._lock:
                    self._waiting -= len(samples)
                    restart, self._restart = self._restart, False
                    chosen, generation = self._chosen, self._generation
                if restart:
                    audio.close()
                    receiver, audio, resampler, lost = Receiver(self._viterbi), self._audio_factory(), None, 0
                    data = DataStreams()
                out = []

                def conceal() -> None:
                    nonlocal lost
                    if receiver.status.frames_lost != lost:
                        missing = audio.lost(receiver.status.frames_lost - lost)
                        lost = receiver.status.frames_lost
                        data.lose()
                        if missing is not None:
                            out.append(missing)

                for frame in receiver.feed(samples):
                    conceal()
                    pcm = audio.take(frame, chosen)
                    if pcm is not None:
                        out.append(pcm)
                    self._take_data(data.take(frame.streams, frame.sdc), frame.sdc)
                conceal()
                sound = []
                for pcm in out:
                    if resampler is None or resampler.rate_hz != pcm.rate:
                        resampler = Resampler(pcm.rate)
                    sound.append(resampler.process(pcm.samples.mean(axis=1)))
                with self._lock:
                    current = generation == self._generation
                    if current and not self._restart:
                        self._decoded.extend(piece for piece in sound if len(piece))
                    if current:
                        self._state = _describe(receiver, audio, None, self._state["playing"], chosen,
                                                self._journalines,
                                                {key: show for key, (_, show) in self._slideshows.items()})
        except Exception:
            log.exception("the DRM decoder stopped")
            self._closed = True
            with self._lock:
                self._state = {**self._state, "state": "unsupported", "why": "the DRM decoder stopped: see the log"}
        finally:
            audio.close()

