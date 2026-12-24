"""A fictitious satellite for the satellites' plugin's tests and the fake
rtl_tcp's "satellite" device (docs/design/plugins.md, The satellites'
tests): its orbital elements, made so that it passes straight over a
fictitious antenna far out at sea at a time given, and its NFM downlink,
a 1 kHz tone at 3 kHz' deviation, whose carrier arrives off by the Doppler
that those elements give, for the fake rtl_tcp's ``sky``.

The same orbit as a weather satellite that sends LRPT (``weather_entry``)
tells Meteor-M's plugin when the fake rtl_tcp's "meteor" device is up.
Its catalogue number, name and frequencies are fictitious, as the test
modulators' identifiers are. The elements are a circular orbit 420 km up,
inclined as the ISS's is, whose node and mean anomaly are found by
Newton's method so that SGP4 puts the point under it on the antenna at the
time given, within a few metres; the Doppler comes from Radiolack's own
predictions (orbits.py), as the fake rtl_tcp's tuner error comes from
r82xx.py. Both need the ``sgp4`` module.
"""

from __future__ import annotations

import datetime
import json
import math
import time
from collections.abc import Callable

import numpy as np

from radiolack.elements import Elements, epoch_text
from radiolack.orbits import Observer, doppler_hz, gmst_rad, propagator

NUMBER = 900_000_001                # fictitious: no catalogue number has nine digits yet
NAME = "Test satellite"
POSITION = (46.0, -30.0)            # far out at sea, as the fake sky's aircraft are
DOWNLINK_HZ = 145_880_000
DOWNLINKS = (DOWNLINK_HZ, 435_880_000)
ALTITUDE_KM = 420.0
INCLINATION_DEG = 51.6
LEAD_S = 600.0                      # the elements' epoch comes this long before the highest point
SETS_AFTER_S = 329.3                # the satellite sets this long after it
TONE_HZ = 1000.0
DEVIATION_HZ = 3000.0
_MU_KM3_S2 = 398_600.8              # WGS 72's, as SGP4 takes it
_EARTH_RADIUS_KM = 6378.135


WEATHER_NAME = "Test weather satellite"
WEATHER_DOWNLINK_HZ = 137_900_000


def weather_entry() -> dict:
    """The satellite as a weather satellite that sends LRPT, Meteor-M's
    images, at WEATHER_DOWNLINK_HZ, as a ``satellite`` command adds it:
    the same orbit as ``satellite_entry``'s."""
    return {"number": NUMBER, "name": WEATHER_NAME, "frequencies": [
        {"frequency_hz": WEATHER_DOWNLINK_HZ, "direction": "downlink", "mode": "OQPSK", "use": "lrpt"}]}


def satellite_entry() -> dict:
    """The satellite as a ``satellite`` command adds it."""
    return {"number": NUMBER, "name": NAME, "frequencies": [
        {"frequency_hz": DOWNLINK_HZ, "direction": "downlink", "mode": "NFM", "use": "voice"},
        {"frequency_hz": DOWNLINKS[1], "direction": "downlink", "mode": "NFM", "use": "aprs"}]}


def overhead(highest_s: float) -> Elements:
    """Elements whose satellite passes over POSITION at ``highest_s``."""
    radius_km = _EARTH_RADIUS_KM + ALTITUDE_KM
    mean_motion = math.sqrt(_MU_KM3_S2 / radius_km ** 3) * 86_400 / (2 * math.pi)    # revolutions a day
    latitude, longitude = (math.radians(value) for value in POSITION)
    inclination = math.radians(INCLINATION_DEG)
    # A first guess for a sphere that does not turn, then Newton's method on SGP4 itself.
    latitude_arg = math.asin(math.sin(latitude) / math.sin(inclination))
    node = (longitude + float(gmst_rad(highest_s))
            - math.atan2(math.cos(inclination) * math.sin(latitude_arg), math.cos(latitude_arg)))
    anomaly = latitude_arg - mean_motion * 2 * math.pi / 86_400 * LEAD_S
    guess = np.array([math.degrees(node) % 360, math.degrees(anomaly) % 360])
    epoch = datetime.datetime.fromtimestamp(highest_s - LEAD_S, datetime.timezone.utc)

    def made(values: np.ndarray) -> Elements:
        return Elements(NUMBER, epoch, mean_motion, 0.0001, INCLINATION_DEG, float(values[0] % 360), 0.0,
                        float(values[1] % 360))

    def miss(values: np.ndarray) -> np.ndarray:
        look = propagator(made(values)).look(Observer(*POSITION), highest_s)
        return np.array([look.latitude_deg - POSITION[0],
                         (look.longitude_deg - POSITION[1] + 180) % 360 - 180])

    for _ in range(8):
        error = miss(guess)
        if np.max(np.abs(error)) < 1e-5:
            break
        jacobian = np.column_stack([(miss(guess + step) - error) / 1e-4 for step in np.eye(2) * 1e-4])
        guess = guess - np.linalg.solve(jacobian, error)
    return made(guess)


def omm(elements: Elements) -> bytes:
    """``elements`` as CelesTrak's OMM in JSON, which Radiolack imports."""
    return json.dumps([{
        "OBJECT_NAME": NAME, "NORAD_CAT_ID": elements.number, "EPOCH": epoch_text(elements.epoch)[:-1],
        "MEAN_MOTION": elements.mean_motion, "ECCENTRICITY": elements.eccentricity,
        "INCLINATION": elements.inclination_deg, "RA_OF_ASC_NODE": elements.raan_deg,
        "ARG_OF_PERICENTER": elements.arg_perigee_deg, "MEAN_ANOMALY": elements.mean_anomaly_deg,
        "BSTAR": 0.0, "MEAN_MOTION_DOT": 0.0, "MEAN_MOTION_DDOT": 0.0}]).encode()


class Downlink:
    """The satellite's NFM downlink at ``frequency_hz``, ``level_db`` over
    the noise in 12.5 kHz, as the fake rtl_tcp's ``sky`` takes it
    (tests/fakes.py): its carrier off by the Doppler at the wall time of
    each call, ``clock``'s, the tone at ``deviation_hz``, none at 0, which
    leaves the carrier alone."""

    def __init__(self, elements: Elements, frequency_hz: float = DOWNLINK_HZ, level_db: float = 25.0,
                 clock: Callable[[], float] = time.time, deviation_hz: float = DEVIATION_HZ) -> None:
        self._deviation_hz = deviation_hz
        self._propagator = propagator(elements)
        self._observer = Observer(*POSITION)
        self._frequency_hz = frequency_hz
        self._level_db = level_db
        self._clock = clock
        self._phase = 0.0
        self._tone_phase = 0.0

    def doppler_hz(self, time_s: float) -> float:
        return doppler_hz(self._frequency_hz, self._propagator.look(self._observer, time_s).range_rate_km_s)

    def samples(self, start_s: float, rate_hz: float, count: int, noise_rms: float,
                offset_hz: float = 0.0) -> np.ndarray:
        carrier_hz = offset_hz + self.doppler_hz(self._clock())
        steps = np.arange(1, count + 1) / rate_hz
        carrier = self._phase + 2 * math.pi * carrier_hz * steps
        tone = self._tone_phase + 2 * math.pi * TONE_HZ * steps
        self._phase = float(carrier[-1] % (2 * math.pi))
        self._tone_phase = float(tone[-1] % (2 * math.pi))
        amplitude = math.sqrt(10 ** (self._level_db / 10) * noise_rms ** 2 / rate_hz * 12_500)
        return (amplitude * np.exp(1j * (carrier + self._deviation_hz / TONE_HZ * np.sin(tone)))).astype(np.complex64)
