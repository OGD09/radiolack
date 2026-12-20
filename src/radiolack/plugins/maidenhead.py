"""Maidenhead locators (docs/design/plugins.md, FT8 and WSPR's decoding):
a locator into the position of its square's centre, the distance and
bearing between two positions, and the great circle between them, for
the map's lines.

A locator, as the IARU's Region 1 adopted it in 1980: a field of two
letters, A to R, 20° of longitude by 10° of latitude from 180° W and
90° S, then a square of two digits, 2° by 1°, then a subsquare of two
letters, A to X, 5' by 2.5', then two digits again, 30" by 15". The
distance and bearing are on a sphere of the Earth's mean radius, as an
operator's logbook gives them.
"""

from __future__ import annotations

import math

EARTH_RADIUS_KM = 6_371.0088

_STEPS = (  # each pair's count, and its size in degrees of longitude
    (18, 20.0),
    (10, 2.0),
    (24, 2.0 / 24),
    (10, 2.0 / 240),
)


def valid(locator: str) -> bool:
    """Whether ``locator`` is a locator of 2, 4, 6 or 8 characters,
    letters in either case."""
    if not isinstance(locator, str) or len(locator) not in (2, 4, 6, 8):
        return False
    text = locator.upper()
    for index, (count, _) in enumerate(_STEPS[:len(text) // 2]):
        for char in text[2 * index:2 * index + 2]:
            if index % 2 == 0:
                if not ("A" <= char <= "Z") or ord(char) - ord("A") >= count:
                    return False
            elif not char.isdigit() or not char.isascii():
                return False
    return True


def position(locator: str) -> tuple[float, float]:
    """The latitude and longitude of the centre of a locator's square.

    Raises ValueError for a string that is not a locator.
    """
    if not valid(locator):
        raise ValueError(f"not a locator: {locator!r}")
    text = locator.upper()
    lon, lat = -180.0, -90.0
    size = 0.0
    for index, (_, size) in enumerate(_STEPS[:len(text) // 2]):
        lon_char, lat_char = text[2 * index], text[2 * index + 1]
        if index % 2 == 0:
            lon += (ord(lon_char) - ord("A")) * size
            lat += (ord(lat_char) - ord("A")) * size / 2
        else:
            lon += int(lon_char) * size
            lat += int(lat_char) * size / 2
    return lat + size / 4, lon + size / 2


def distance_km(one: tuple[float, float], other: tuple[float, float]) -> float:
    """The great circle's distance between two positions, in km."""
    lat1, lon1, lat2, lon2 = map(math.radians, (*one, *other))
    a = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def bearing_deg(one: tuple[float, float], other: tuple[float, float]) -> float:
    """The initial bearing from one position towards another, in degrees
    from true north, 0 to 360."""
    lat1, lon1, lat2, lon2 = map(math.radians, (*one, *other))
    y = math.sin(lon2 - lon1) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(lon2 - lon1)
    return math.degrees(math.atan2(y, x)) % 360.0


def great_circle(one: tuple[float, float], other: tuple[float, float],
                 points: int = 64) -> list[list[float]]:
    """``points`` positions, at least 2, along the shorter great circle from
    one position to the other, each a latitude and a longitude within ±180°."""
    points = max(2, points)
    lat1, lon1, lat2, lon2 = map(math.radians, (*one, *other))
    a = (math.cos(lat1) * math.cos(lon1), math.cos(lat1) * math.sin(lon1), math.sin(lat1))
    b = (math.cos(lat2) * math.cos(lon2), math.cos(lat2) * math.sin(lon2), math.sin(lat2))
    dot = max(-1.0, min(1.0, sum(p * q for p, q in zip(a, b))))
    angle = math.acos(dot)
    if angle > 1.0 and math.sin(angle) < 1e-9:
        # Antipodes: every great circle joins them, none is shorter.
        return [[round(one[0], 5), round(one[1], 5)], [round(other[0], 5), round(other[1], 5)]]
    out = []
    for step in range(points):
        t = step / (points - 1)
        if angle < 1e-12:
            v = a
        else:
            wa = math.sin((1 - t) * angle) / math.sin(angle)
            wb = math.sin(t * angle) / math.sin(angle)
            v = tuple(wa * p + wb * q for p, q in zip(a, b))
        lat = math.degrees(math.atan2(v[2], math.hypot(v[0], v[1])))
        lon = math.degrees(math.atan2(v[1], v[0]))
        out.append([round(lat, 5), round(lon, 5)])
    return out
