"""AIS's messages made from known content, as a ship's transponder sends
them, for the tests and tools/measure_plugins.py (docs/design/plugins.md,
AIS, AIS's tests): fictitious vessels, their MMSIs under MID 200, which
the ITU gives no country, and their positions far out at sea in the
South Pacific, never a recording.

Written from Recommendation ITU-R M.1371-6 (02/2026), apart from the
plugin's code (radiolack/plugins/gmsk.py and ais_link.py) and from
AIS-catcher's, by other means where there are two, so that the tests
compare two computations: ``fcs`` computes the frame check sequence bit
after bit from its polynomial, where the decoder reads a table (Annex 2,
A2-3.2.2.6, ISO/IEC 13239's CRC preset to ones); ``message_bits`` writes
a message's fields most significant bit first, from the tables of
Annex 8 (``position_report``, ``class_b_position``, ``static_voyage``),
text in six-bit ASCII; ``packet`` lays out what the air carries (A2-3.2.2,
Fig. 6): ramp up, a 24-bit training sequence of alternating bits, the
start flag, the data in bytes each least significant bit first (Annex 2,
A2-3.3.7's last paragraphs), the FCS, a zero stuffed after five ones
between the flags, the end flag; ``nrzi`` writes the levels, a zero
changing the level (A2-2.6); ``gmsk`` frequency-modulates them, a
Gaussian filter of BT 0.4 (A2-2.3.1.2) on the levels and a modulation
index of 0.5 (A2-2.3.2), 2,400 Hz of peak deviation at 9,600 bit/s,
computed from the Gaussian's integral at 32 points a bit and the phase
then read at each sample's time, a clock off by ``clock_ppm``.

``Transmission`` is a message sent on AIS 1 (channel A, 25 kHz under the
middle) or AIS 2 (B, 25 kHz above), at a carrier offset and a C/N
measured in 25 kHz, its power ramped up over the 8 bits of A2-3.2.2.9's
ramp and down after the end flag; ``Scene`` lays transmissions over
white noise as complex samples centred between the two channels, block
after block; ``alone``, ``busy`` and ``quiet`` make the measure's scenes:
the messages of each level one slot apart on both channels at once, the
slots of a busy pair of channels, and noise alone.

It imports only NumPy, so that the measure can load it from its file
without the tests' package.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

BAUD = 9_600.0
BT = 0.4
DEVIATION_HZ = 2_400.0                  # modulation index 0.5: a quarter of the bit rate
CHANNELS_HZ = {"A": -25_000.0, "B": 25_000.0}   # AIS 1 and AIS 2 around 162.000 MHz
NOISE_BANDWIDTH_HZ = 25_000.0           # where a C/N is measured
NOISE_DENSITY = 1e-9                    # the noise's power per hertz, in full scale's units
SLOT_S = 60.0 / 2_250                   # 26.67 ms
RAMP_BITS = 8
TRAINING_BITS = 24
TAIL_BITS = 3                           # the power ramped down after the end flag
FLAG = (0, 1, 1, 1, 1, 1, 1, 0)
POLYNOMIAL = 0x8408                     # x^16 + x^12 + x^5 + 1, bit-reversed, for the serial register
SAMPLES_PER_BIT = 32                    # the frequency's grid, before the phase is read at the samples' times
GAUSSIAN_SPAN = 3                       # bits on either side of a bit's centre
LEVELS_DB = (6.0, 8.0, 10.0, 12.0, 14.0, 16.0, 20.0)
OFFSET_HZ = 1_000.0                     # the transmitters' carriers, within this of their channel's
CLOCK_PPM = 50.0                        # A2-2.4's tolerance on the bit rate
MID = 200                               # no country's
SIX_BIT = "@ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]^_ !\"#$%&'()*+,-./0123456789:;<=>?"
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


# The messages' fields.

def field_bits(value: int, width: int) -> list[int]:
    """``value`` in ``width`` bits, most significant first, a negative one
    in two's complement."""
    if not -(1 << (width - 1)) <= value < (1 << width):
        raise ValueError(f"{value} does not fit in {width} bits")
    value &= (1 << width) - 1
    return [(value >> (width - 1 - index)) & 1 for index in range(width)]


def text_bits(text: str, characters: int) -> list[int]:
    """``text`` in six-bit ASCII, padded with @ to ``characters``."""
    text = text.upper()[:characters].ljust(characters, "@")
    bits: list[int] = []
    for character in text:
        bits += field_bits(SIX_BIT.index(character), 6)
    return bits


def position_report(mmsi: int, latitude: float, longitude: float, speed_kn: float = 12.3,
                    course_deg: float = 87.5, heading_deg: int = 88, status: int = 0, kind: int = 1,
                    second: int = 30) -> list[int]:
    """Message 1, 2 or 3 (Annex 8, Table 46): 168 bits."""
    return (field_bits(kind, 6) + field_bits(0, 2) + field_bits(mmsi, 30) + field_bits(status, 4)
            + field_bits(0, 8) + field_bits(round(speed_kn * 10), 10) + field_bits(1, 1)
            + field_bits(round(longitude * 600_000), 28) + field_bits(round(latitude * 600_000), 27)
            + field_bits(round(course_deg * 10), 12) + field_bits(heading_deg, 9) + field_bits(second, 6)
            + field_bits(0, 2) + field_bits(0, 3) + field_bits(0, 1) + field_bits(0x1234, 19))


def class_b_position(mmsi: int, latitude: float, longitude: float, speed_kn: float = 5.4,
                     course_deg: float = 210.0, heading_deg: int = 511, second: int = 12) -> list[int]:
    """Message 18 (Annex 8, Table 68): 168 bits, a CS unit with SOTDMA's
    communication state."""
    return (field_bits(18, 6) + field_bits(0, 2) + field_bits(mmsi, 30) + field_bits(0, 8)
            + field_bits(round(speed_kn * 10), 10) + field_bits(0, 1)
            + field_bits(round(longitude * 600_000), 28) + field_bits(round(latitude * 600_000), 27)
            + field_bits(round(course_deg * 10), 12) + field_bits(heading_deg, 9) + field_bits(second, 6)
            + field_bits(0, 2) + field_bits(1, 1) + field_bits(0, 1) + field_bits(0, 1) + field_bits(1, 1)
            + field_bits(0, 1) + field_bits(0, 1) + field_bits(0, 1) + field_bits(0, 1) + field_bits(0x0567, 19))


def static_voyage(mmsi: int, name: str, call_sign: str, destination: str, ship_type: int = 70,
                  imo: int = 9_000_001) -> list[int]:
    """Message 5 (Annex 8, Table 50): 424 bits, two slots; A 120 m, B 30 m,
    C 10 m and D 12 m from the bow, the stern, port and starboard
    (Figure 38), an ETA on 24 December at 18:30 and a draught of 8.4 m."""
    return (field_bits(5, 6) + field_bits(0, 2) + field_bits(mmsi, 30) + field_bits(1, 2)
            + field_bits(imo, 30) + text_bits(call_sign, 7) + text_bits(name, 20) + field_bits(ship_type, 8)
            + field_bits(120, 9) + field_bits(30, 9) + field_bits(10, 6) + field_bits(12, 6) + field_bits(1, 4)
            + field_bits(12, 4) + field_bits(24, 5) + field_bits(18, 5) + field_bits(30, 6)
            + field_bits(84, 8) + text_bits(destination, 20) + field_bits(0, 1) + field_bits(0, 1))



def position_bits(latitude: float | None, longitude: float | None, scale: float = 600_000.0,
                  width: int = 28) -> list[int]:
    """A longitude then a latitude, one bit narrower, in units of ``scale``
    a degree; 181° and 91° where either is None, not available."""
    longitude_units = round((181.0 if longitude is None else longitude) * scale)
    latitude_units = round((91.0 if latitude is None else latitude) * scale)
    return field_bits(longitude_units, width) + field_bits(latitude_units, width - 1)


def dimension_bits(a: int, b: int, c: int, d: int) -> list[int]:
    """Figure 38: A and B in 9 bits, C and D in 6, A first."""
    return field_bits(a, 9) + field_bits(b, 9) + field_bits(c, 6) + field_bits(d, 6)


def base_station(mmsi: int, latitude: float, longitude: float, utc: tuple[int, int, int, int, int, int],
                 kind: int = 4) -> list[int]:
    """Message 4 or 11 (Annex 8, Table 49): 168 bits; ``utc`` its year,
    month, day, hour, minute and second, 0, 0, 0, 24, 60, 60 where not
    available."""
    year, month, day, hour, minute, second = utc
    return (field_bits(kind, 6) + field_bits(0, 2) + field_bits(mmsi, 30) + field_bits(year, 14)
            + field_bits(month, 4) + field_bits(day, 5) + field_bits(hour, 5) + field_bits(minute, 6)
            + field_bits(second, 6) + field_bits(1, 1) + position_bits(latitude, longitude) + field_bits(7, 4)
            + field_bits(0, 1) + field_bits(0, 9) + field_bits(0, 1) + field_bits(0x2345, 19))


def sar_aircraft(mmsi: int, latitude: float, longitude: float, altitude_m: int = 450, speed_kn: int = 120,
                 course_deg: float = 300.0) -> list[int]:
    """Message 9 (Annex 8, Table 57): 168 bits, the altitude in metres and
    the speed in whole knots."""
    return (field_bits(9, 6) + field_bits(0, 2) + field_bits(mmsi, 30) + field_bits(altitude_m, 12)
            + field_bits(speed_kn, 10) + field_bits(1, 1) + position_bits(latitude, longitude)
            + field_bits(round(course_deg * 10), 12) + field_bits(20, 6) + field_bits(0, 1) + field_bits(0, 7)
            + field_bits(1, 1) + field_bits(0, 3) + field_bits(0, 1) + field_bits(0, 1) + field_bits(0, 1)
            + field_bits(0x0456, 19))


def safety_broadcast(mmsi: int, text: str) -> list[int]:
    """Message 14 (Annex 8, Table 61): its text in six-bit ASCII, as long
    as it is."""
    return field_bits(14, 6) + field_bits(0, 2) + field_bits(mmsi, 30) + field_bits(0, 2) + text_bits(text, len(text))


def class_b_extended(mmsi: int, latitude: float, longitude: float, name: str, ship_type: int = 37,
                     speed_kn: float = 6.5, course_deg: float = 15.0, heading_deg: int = 16) -> list[int]:
    """Message 19 (Annex 8, Table 69): 312 bits, the position and static
    data of an older class B unit, 12 m long and 4 m wide."""
    return (field_bits(19, 6) + field_bits(0, 2) + field_bits(mmsi, 30) + field_bits(0, 8)
            + field_bits(round(speed_kn * 10), 10) + field_bits(0, 1) + position_bits(latitude, longitude)
            + field_bits(round(course_deg * 10), 12) + field_bits(heading_deg, 9) + field_bits(40, 6)
            + field_bits(0, 4) + text_bits(name, 20) + field_bits(ship_type, 8) + dimension_bits(8, 4, 2, 2)
            + field_bits(1, 4) + field_bits(0, 1) + field_bits(0, 1) + field_bits(0, 1) + field_bits(0, 4))


def aid_to_navigation(mmsi: int, latitude: float, longitude: float, name: str, extension: str = "",
                      aton_type: int = 25, virtual: bool = False, off_position: bool = False) -> list[int]:
    """Message 21 (Annex 8, Table 71): 272 bits and the name's extension,
    up to 14 characters, the spare bits that follow it filling the last
    byte."""
    bits = (field_bits(21, 6) + field_bits(0, 2) + field_bits(mmsi, 30) + field_bits(aton_type, 5)
            + text_bits(name, 20) + field_bits(1, 1) + position_bits(latitude, longitude) + dimension_bits(1, 1, 1, 1)
            + field_bits(7, 4) + field_bits(30, 6) + field_bits(int(off_position), 1) + field_bits(0, 8)
            + field_bits(0, 1) + field_bits(int(virtual), 1) + field_bits(0, 1) + field_bits(0, 1)
            + text_bits(extension, len(extension)))
    return bits + [0] * (-len(bits) % 8)


def static_data_a(mmsi: int, name: str) -> list[int]:
    """Message 24, part A (Annex 8, Table 76): 160 bits."""
    return field_bits(24, 6) + field_bits(0, 2) + field_bits(mmsi, 30) + field_bits(0, 2) + text_bits(name, 20)


def static_data_b(mmsi: int, call_sign: str, ship_type: int = 36, mothership: int | None = None) -> list[int]:
    """Message 24, part B (Annex 8, Tables 77 and 78): 168 bits, a sailing
    yacht 11 m long and 3 m wide, its unit's maker "TST"; or, for an
    auxiliary craft, ``mothership``'s MMSI in the dimensions' 30 bits."""
    sizes = dimension_bits(7, 4, 1, 2) if mothership is None else field_bits(mothership, 30)
    return (field_bits(24, 6) + field_bits(0, 2) + field_bits(mmsi, 30) + field_bits(1, 2)
            + field_bits(ship_type, 8) + text_bits("TST", 3) + field_bits(1, 4) + field_bits(12345, 20)
            + text_bits(call_sign, 7) + sizes + field_bits(1, 4) + field_bits(0, 2))


def long_range(mmsi: int, latitude: float, longitude: float, speed_kn: int = 11, course_deg: int = 95,
               status: int = 0) -> list[int]:
    """Message 27 (Annex 8, Table 83): 96 bits, the position in tenths of
    a minute."""
    return (field_bits(27, 6) + field_bits(3, 2) + field_bits(mmsi, 30) + field_bits(0, 1) + field_bits(0, 1)
            + field_bits(status, 4) + position_bits(latitude, longitude, 600.0, 18) + field_bits(speed_kn, 6)
            + field_bits(course_deg, 9) + field_bits(0, 1) + field_bits(0, 1))


# IMO SN.1/Circ.289, Annex, Table 1.1: the meteorological and hydrographic data's measures after the time, in
# order, each's width and the code that it sends when not available.
WEATHER_FIELDS = (
    ("wind_speed", 7, 127), ("wind_gust", 7, 127), ("wind_direction", 9, 360), ("wind_gust_direction", 9, 360),
    ("air_temperature", 11, -1024), ("humidity", 7, 101), ("dew_point", 10, 501), ("pressure", 9, 511),
    ("pressure_tendency", 2, 3), ("visibility", 8, 127), ("water_level", 12, 4001), ("water_level_trend", 2, 3),
    ("current_speed", 8, 255), ("current_direction", 9, 360), ("current_2_speed", 8, 255),
    ("current_2_direction", 9, 360), ("current_2_depth", 5, 31), ("current_3_speed", 8, 255),
    ("current_3_direction", 9, 360), ("current_3_depth", 5, 31), ("wave_height", 8, 255), ("wave_period", 6, 63),
    ("wave_direction", 9, 360), ("swell_height", 8, 255), ("swell_period", 6, 63), ("swell_direction", 9, 360),
    ("sea_state", 4, 13), ("water_temperature", 10, 501), ("precipitation", 3, 7), ("salinity", 9, 510),
    ("ice", 2, 3),
)


def weather(mmsi: int, latitude: float | None, longitude: float | None, day: int = 15, hour: int = 14,
            minute: int = 30, **codes: int) -> list[int]:
    """Message 8 with DAC 1 and FI 31 (SN.1/Circ.289, Annex, Table 1.1):
    360 bits, the position in thousandths of a minute, 181° and 91° where
    None, the time, then each measure as the code that ``codes`` gives in
    the circular's units, else its code for "not available"."""
    unknown = set(codes) - {name for name, _, _ in WEATHER_FIELDS}
    if unknown:
        raise ValueError(f"no such field: {sorted(unknown)}")
    bits = (field_bits(8, 6) + field_bits(0, 2) + field_bits(mmsi, 30) + field_bits(0, 2) + field_bits(1, 10)
            + field_bits(31, 6) + position_bits(latitude, longitude, 60_000.0, 25) + field_bits(1, 1)
            + field_bits(day, 5) + field_bits(hour, 5) + field_bits(minute, 6))
    for name, width, not_available in WEATHER_FIELDS:
        bits += field_bits(codes.get(name, not_available), width)
    return bits + field_bits(0, 10)


def application(mmsi: int, fi: int, data: Sequence[int], dac: int = 1) -> list[int]:
    """Message 8 (Annex 8, Table 55) carrying ``data`` after its DAC and
    FI, its spare bits filling the last byte."""
    bits = field_bits(8, 6) + field_bits(0, 2) + field_bits(mmsi, 30) + field_bits(0, 2) + field_bits(dac, 10)
    bits += field_bits(fi, 6) + list(data)
    return bits + [0] * (-len(bits) % 8)


def coded(fields: Sequence[tuple[str, int, int]], codes: dict[str, int]) -> list[int]:
    """Each of ``fields``, its name, width and code when not available, as
    the code that ``codes`` gives, else that one; a name that ``fields``
    lacks refused."""
    unknown = set(codes) - {name for name, _, _ in fields}
    if unknown:
        raise ValueError(f"no such field: {sorted(unknown)}")
    bits: list[int] = []
    for name, width, not_available in fields:
        bits += field_bits(codes.get(name, not_available), width)
    return bits


# SN.1/Circ.289, Annex, Table 4.1: the extended static data's fields between the SOLAS equipment and Lloyd's
# ship type, and after it, as coded.
EXTENDED_BEFORE = (("ice_class", 4, 15), ("shaft_power", 18, 262_143), ("vhf_channel", 12, 0))
EXTENDED_AFTER = (("gross_tonnage", 18, 262_143), ("loading", 2, 0), ("heavy_fuel_oil", 2, 0),
                  ("light_fuel_oil", 2, 0), ("diesel", 2, 0), ("bunker", 14, 16_383), ("persons", 13, 0))


def extended_static(mmsi: int, air_draught_cm: int = 0, ports: tuple[str, str, str] = ("", "", ""),
                    equipment: Sequence[int] = (), lloyds_type: str = "", **codes: int) -> list[int]:
    """Message 8 with DAC 1 and FI 24 (Table 4.1): 360 bits, the air
    draught in centimetres, the last, next and second ports of call, the
    SOLAS equipment's 26 states, 0 for those that ``equipment`` leaves
    out, then the other fields as ``codes`` gives them."""
    states = list(equipment) + [0] * (26 - len(equipment))
    data = field_bits(0, 10) + field_bits(air_draught_cm, 13)
    data += [bit for port in ports for bit in text_bits(port, 5)]
    data += [bit for state in states for bit in field_bits(state, 2)]
    before = {name for name, _, _ in EXTENDED_BEFORE}
    data += coded(EXTENDED_BEFORE, {key: value for key, value in codes.items() if key in before})
    data += text_bits(lloyds_type, 7)
    data += coded(EXTENDED_AFTER, {key: value for key, value in codes.items() if key not in before})
    return application(mmsi, 24, data + field_bits(0, 10))


def vts_targets(mmsi: int, targets: Sequence[tuple[int, int | str, float | None, float | None, int, int, int]],
                fi: int = 17) -> list[int]:
    """Message 8 with DAC 1 and FI 17 (Tables 6.1 and 6.2), or ``fi``, 16,
    the older broadcast that lays them out alike: each target its
    identifier's type, its identifier, a number or a text of up to 7
    characters, its latitude and longitude, 91° and 181° where None, in
    thousandths of a minute, its course, second and speed as coded."""
    data: list[int] = []
    for kind, identifier, latitude, longitude, course, second, speed in targets:
        data += field_bits(kind, 2)
        data += field_bits(identifier, 42) if isinstance(identifier, int) else text_bits(identifier, 7)
        data += field_bits(0, 4)
        data += field_bits(round((91.0 if latitude is None else latitude) * 60_000), 24)
        data += field_bits(round((181.0 if longitude is None else longitude) * 60_000), 25)
        data += field_bits(course, 9) + field_bits(second, 6) + field_bits(speed, 8)
    return application(mmsi, fi, data)


def traffic_signal(mmsi: int, name: str, latitude: float | None, longitude: float | None, service: int = 1,
                   signal: int = 2, hour: int = 24, minute: int = 60, next_signal: int = 0) -> list[int]:
    """Message 8 with DAC 1 and FI 19 (Tables 8.1 and 8.2): 360 bits."""
    data = (field_bits(0, 10) + text_bits(name, 20) + position_bits(latitude, longitude, 60_000.0, 25)
            + field_bits(service, 2) + field_bits(signal, 5) + field_bits(hour, 5) + field_bits(minute, 6)
            + field_bits(next_signal, 5) + field_bits(0, 102))
    return application(mmsi, 19, data)


# Table 10.1: a ship's own weather observation's fields after its time, in order.
SHIP_WEATHER_FIELDS = (
    ("present_weather", 4, 8), ("visibility", 8, 127), ("humidity", 7, 101), ("wind_speed", 7, 127),
    ("wind_direction", 9, 360), ("pressure", 9, 403), ("pressure_tendency", 4, 15), ("air_temperature", 11, -1024),
    ("water_temperature", 10, 501), ("wave_period", 6, 63), ("wave_height", 8, 255), ("wave_direction", 9, 360),
    ("swell_height", 8, 255), ("swell_direction", 9, 360), ("swell_period", 6, 63))


def ship_weather(mmsi: int, location: str, latitude: float | None, longitude: float | None, day: int = 15,
                 hour: int = 14, minute: int = 30, **codes: int) -> list[int]:
    """Message 8 with DAC 1 and FI 21 in the ship's own variant (Table
    10.1): 360 bits."""
    data = (field_bits(0, 1) + text_bits(location, 20) + position_bits(latitude, longitude, 60_000.0, 25)
            + field_bits(day, 5) + field_bits(hour, 5) + field_bits(minute, 6) + coded(SHIP_WEATHER_FIELDS, codes))
    return application(mmsi, 21, data + field_bits(0, 3))


# Table 10.2: WMO's variant's fields after the type, in order.
WMO_FIELDS = (
    ("longitude", 16, 65_535), ("latitude", 15, 32_767), ("month", 4, 15), ("day", 6, 63), ("hour", 5, 31),
    ("minute", 3, 7), ("course", 7, 127), ("speed", 5, 31), ("heading", 7, 127), ("pressure", 11, 2047),
    ("pressure_change", 10, 1023), ("pressure_tendency", 4, 15), ("wind_direction", 7, 127),
    ("wind_speed", 8, 255), ("relative_wind_direction", 7, 127), ("relative_wind_speed", 8, 255),
    ("gust_speed", 8, 255), ("gust_direction", 7, 127), ("air_temperature", 10, 1023), ("humidity", 7, 127),
    ("sea_temperature", 9, 511), ("visibility", 6, 63), ("present_weather", 9, 511), ("past_weather_1", 5, 31),
    ("past_weather_2", 5, 31), ("cloud_cover", 4, 15), ("low_cloud_amount", 4, 15), ("low_cloud_type", 6, 63),
    ("middle_cloud_type", 6, 63), ("high_cloud_type", 6, 63), ("cloud_base", 7, 127), ("wave_period", 5, 31),
    ("wave_height", 6, 63), ("swell_direction", 6, 63), ("swell_period", 5, 31), ("swell_height", 6, 63),
    ("swell_2_direction", 6, 63), ("swell_2_period", 5, 31), ("swell_2_height", 6, 63), ("ice_deposit", 7, 127),
    ("ice_accretion_rate", 3, 7), ("ice_accretion_cause", 3, 7), ("sea_ice_concentration", 5, 31),
    ("ice_amount", 4, 15), ("ice_situation", 5, 31), ("ice_development", 5, 31), ("ice_edge_bearing", 4, 15))


def wmo_weather(mmsi: int, **codes: int) -> list[int]:
    """Message 8 with DAC 1 and FI 21 in WMO's variant (Table 10.2): 360
    bits, each field as ``codes`` gives it, else not available."""
    return application(mmsi, 21, field_bits(1, 1) + coded(WMO_FIELDS, codes))


def text_description(mmsi: int, text: str) -> list[int]:
    """Message 8 with DAC 1 and FI 29 (Table 14.1): its text in six-bit
    ASCII, as long as it is."""
    return application(mmsi, 29, field_bits(0, 10) + text_bits(text, len(text)))


def text_telegram(mmsi: int, text: str, sequence: int = 0, acknowledge: int = 0) -> list[int]:
    """Message 8 with DAC 1 and FI 0, ITU-R M.1371's text using 6-bit
    ASCII: the acknowledgement's flag, an 11-bit sequence number, then
    the text as long as it is."""
    return application(mmsi, 0, field_bits(acknowledge, 1) + field_bits(sequence, 11) + text_bits(text, len(text)))


# SN/Circ.236's meteorological and hydrographic data (FI 11), as gpsd's AIVDM page (1.58) lays it out: the
# measures after the time, in order, each's width and its code when not available.
LEGACY_WEATHER_FIELDS = (
    ("wind_speed", 7, 127), ("wind_gust", 7, 127), ("wind_direction", 9, 511), ("wind_gust_direction", 9, 511),
    ("air_temperature", 11, 2047), ("humidity", 7, 127), ("dew_point", 10, 1023), ("pressure", 9, 511),
    ("pressure_tendency", 2, 3), ("visibility", 8, 255), ("water_level", 9, 511), ("water_level_trend", 2, 3),
    ("current_speed", 8, 255), ("current_direction", 9, 511), ("current_2_speed", 8, 255),
    ("current_2_direction", 9, 511), ("current_2_depth", 5, 31), ("current_3_speed", 8, 255),
    ("current_3_direction", 9, 511), ("current_3_depth", 5, 31), ("wave_height", 8, 255), ("wave_period", 6, 63),
    ("wave_direction", 9, 511), ("swell_height", 8, 255), ("swell_period", 6, 63), ("swell_direction", 9, 511),
    ("sea_state", 4, 13), ("water_temperature", 10, 1023), ("precipitation", 3, 7), ("salinity", 9, 511),
    ("ice", 2, 3),
)


def legacy_weather(mmsi: int, latitude: float | None, longitude: float | None, day: int = 15, hour: int = 14,
                   minute: int = 30, **codes: int) -> list[int]:
    """Message 8 with DAC 1 and FI 11: 352 bits, the latitude before the
    longitude in thousandths of a minute, 91° and 181° where None, the
    time, then each measure as ``codes`` gives it, else not available."""
    data = (field_bits(round((91.0 if latitude is None else latitude) * 60_000), 24)
            + field_bits(round((181.0 if longitude is None else longitude) * 60_000), 25)
            + field_bits(day, 5) + field_bits(hour, 5) + field_bits(minute, 6) + coded(LEGACY_WEATHER_FIELDS, codes))
    return application(mmsi, 11, data + field_bits(0, 6))


def dangerous_cargo(mmsi: int, report: int, cargo_class: int, category: int, identifier: int, quantity: int
                    ) -> list[int]:
    """Message 8 with DAC 1 and FI 25, the broadcast that AIS-catcher
    alone reads (v0.71): a report's type in 8 bits, a class and a category
    in 4, an identifier in 13 and a quantity in tenths in 10, a spare
    bit."""
    data = (field_bits(report, 8) + field_bits(cargo_class, 4) + field_bits(category, 4) + field_bits(identifier, 13)
            + field_bits(quantity, 10) + field_bits(0, 1))
    return application(mmsi, 25, data)


# Inland AIS, DAC 200: CESNI's ES-RIS 2027, Part II, Chapter 3 and Annex 15, and VTT 1.2's older messages as gpsd's
# AIVDM page (1.58) lays them out.

def inland_static(mmsi: int, eni: str = "", length_dm: int = 0, beam_dm: int = 0, kind: int = 0, cones: int = 5,
                  draught_cm: int = 0, loaded: int = 0, qualities: tuple[int, int, int] = (0, 0, 0)) -> list[int]:
    """Message 8 with DAC 200 and FI 10 (Table II-5): 168 bits, each field
    as given, its default otherwise."""
    data = (text_bits(eni, 8) + field_bits(length_dm, 13) + field_bits(beam_dm, 10) + field_bits(kind, 14)
            + field_bits(cones, 3) + field_bits(draught_cm, 11) + field_bits(loaded, 2)
            + [bit for quality in qualities for bit in field_bits(quality, 1)] + field_bits(0, 8))
    return application(mmsi, 10, data, dac=200)


def inland_persons(mmsi: int, crew: int = 255, passengers: int = 8191, personnel: int = 255) -> list[int]:
    """Message 8 with DAC 200 and FI 55, Table II-6's data broadcast: the
    crew, passengers and shipboard personnel, 255, 8191 and 255 unknown."""
    data = field_bits(crew, 8) + field_bits(passengers, 13) + field_bits(personnel, 8) + field_bits(0, 51)
    return application(mmsi, 55, data, dac=200)


def isrs_bits(country: str, section: str, reference: str | None, hectometre: int) -> list[int]:
    """An ISRS Location Code's parts as Annex 15 sends them: the UN country
    code in 2 characters, the fairway section in 5, the object reference
    in 5 unless None, the fairway hectometre in 17 bits."""
    bits = text_bits(country, 2) + text_bits(section, 5)
    if reference is not None:
        bits += text_bits(reference, 5)
    return bits + field_bits(hectometre, 17)


def bridge_clearance(mmsi: int, country: str, section: str, reference: str, hectometre: int, clearance_cm: int,
                     minutes: int = 2047, accuracy: int = 0, version: int = 2) -> list[int]:
    """Message 8 with DAC 200 and FI 25 (Table 15-9): 178 bits."""
    data = (field_bits(version, 3) + isrs_bits(country, section, reference, hectometre) + field_bits(clearance_cm, 14)
            + field_bits(minutes, 11) + field_bits(accuracy, 5))
    return application(mmsi, 25, data, dac=200)


def water_levels(mmsi: int, country: str, gauges: Sequence[tuple[int, int, int | None]], version: int = 0
                 ) -> list[int]:
    """Message 8 with DAC 200 and FI 26 (Table 15-10): 168 bits, up to
    three gauges, each its ID, reference and level in centimetres, None
    unknown (-65536), the others empty."""
    data = field_bits(version, 3) + text_bits(country, 2)
    for gauge, reference, level in list(gauges) + [(0, 0, None)] * (3 - len(gauges)):
        data += field_bits(gauge, 11) + field_bits(reference, 3) + field_bits(-65_536 if level is None else level, 17)
    return application(mmsi, 26, data + field_bits(0, 4), dac=200)


def signal_station(mmsi: int, country: str, section: str, station_type: int, number: int, hectometre: int,
                   form: int, lights: Sequence[int], orientation: int = 511, impact: int = 0, version: int = 1
                   ) -> list[int]:
    """Message 8 with DAC 200 and FI 41 (Table 15-11): 168 bits, the nine
    lights' states as given, 0 for those left out."""
    states = list(lights) + [0] * (9 - len(lights))
    data = (field_bits(version, 3) + text_bits(country, 2) + text_bits(section, 5) + field_bits(station_type, 3)
            + field_bits(number, 4) + field_bits(hectometre, 17) + field_bits(form, 4) + field_bits(orientation, 9)
            + field_bits(impact, 3) + [bit for state in states for bit in field_bits(state, 3)])
    return application(mmsi, 41, data, dac=200)


def isrs_text(mmsi: int, country: str, section: str, reference: str, hectometre: int, text: str, version: int = 1
              ) -> list[int]:
    """Message 8 with DAC 200 and FI 44 (Table 15-22): the place, then the
    text as long as it is."""
    data = field_bits(version, 3) + isrs_bits(country, section, reference, hectometre) + text_bits(text, len(text))
    return application(mmsi, 44, data, dac=200)


def signal_status(mmsi: int, latitude: float | None, longitude: float | None, form: int, status: int,
                  orientation: int = 511, impact: int = 0) -> list[int]:
    """Message 8 with DAC 200 and FI 40, VTT 1.2's signal status as gpsd's
    page lays it out: 168 bits, the position in ten-thousandths of a
    minute, the lights a decimal number of nine digits."""
    data = (position_bits(latitude, longitude) + field_bits(form, 4) + field_bits(orientation, 9)
            + field_bits(impact, 3) + field_bits(status, 30) + field_bits(0, 11))
    return application(mmsi, 40, data, dac=200)


def emma_warning(mmsi: int, start: tuple[int, int, int, int, int], end: tuple[int, int, int, int, int],
                 from_place: tuple[float | None, float | None], to_place: tuple[float | None, float | None],
                 kind: int, intensity: int, wind: int, minimum: int = 255, maximum: int = 255) -> list[int]:
    """Message 8 with DAC 200 and FI 23, VTT 1.2's EMMA warning as gpsd's
    page lays it out: 256 bits; ``start`` and ``end`` their years since
    2000, months, days, hours and minutes, the places' latitudes and
    longitudes, the values' magnitudes in 8 bits after their sign's."""
    data: list[int] = []
    for year, month, day, _, _ in (start, end):
        data += field_bits(year, 8) + field_bits(month, 4) + field_bits(day, 5)
    for *_, hour, minute in (start, end):
        data += field_bits(hour, 5) + field_bits(minute, 6)
    for latitude, longitude in (from_place, to_place):
        data += position_bits(latitude, longitude)
    data += field_bits(kind, 4) + field_bits(minimum, 9) + field_bits(maximum, 9) + field_bits(intensity, 2)
    return application(mmsi, 23, data + field_bits(wind, 4) + field_bits(0, 6), dac=200)


def convoy(mmsi: int, formation: int, barges: Sequence[tuple[int, int]], version: int = 0) -> list[int]:
    """Message 8 with DAC 200 and FI 11 (Table 15-2): the formation code,
    then each barge's ENI as a number of 27 bits and its load."""
    data = field_bits(version, 3) + field_bits(formation, 9)
    for eni, load in barges:
        data += field_bits(eni, 27) + field_bits(load, 2)
    return application(mmsi, 11, data, dac=200)


def control_message(mmsi: int, country: str, section: str, start_km: int, end_km: int, dac: int, fi: int,
                    timeout: int = 120, interval: int = 0, enable: int = 1, version: int = 1) -> list[int]:
    """Message 8 with DAC 200 and FI 1 (Table 15-6): 168 bits."""
    data = (field_bits(version, 3) + text_bits(country, 2) + text_bits(section, 5) + field_bits(start_km, 12)
            + field_bits(end_km, 12) + field_bits(dac, 10) + field_bits(fi, 6) + field_bits(timeout, 11)
            + field_bits(interval, 8) + field_bits(enable, 1) + field_bits(0, 7))
    return application(mmsi, 1, data, dac=200)


# Tables 15-16 to 15-20: a geographic notice's sub-areas, 96 bits each, a position in ten-thousandths of a minute,
# 181° and 91° where None, its precision the default, 4.
def inland_circle(latitude: float | None, longitude: float | None, radius: int, scale: int = 0, link: int = 0
                  ) -> list[int]:
    """A circle, or a point where ``radius`` is 0, its ``link`` 1 or 2 going
    on to a polyline's or a polygon's next point (Table 15-16)."""
    return (field_bits(0, 3) + field_bits(scale, 2) + position_bits(latitude, longitude) + field_bits(4, 3)
            + field_bits(radius, 12) + field_bits(link, 2) + field_bits(0, 19))


def inland_rectangle(latitude: float, longitude: float, east: int, north: int, orientation: int = 0,
                     scale: int = 0) -> list[int]:
    """A rectangle from its corner (Table 15-17)."""
    return (field_bits(1, 3) + field_bits(scale, 2) + position_bits(latitude, longitude) + field_bits(4, 3)
            + field_bits(east, 8) + field_bits(north, 8) + field_bits(orientation, 9) + field_bits(0, 8))


def inland_sector(latitude: float, longitude: float, radius: int, left: int, right: int, scale: int = 0
                  ) -> list[int]:
    """A sector, clockwise from its left boundary to its right (Table 15-18)."""
    return (field_bits(2, 3) + field_bits(scale, 2) + position_bits(latitude, longitude) + field_bits(4, 3)
            + field_bits(radius, 12) + field_bits(left, 9) + field_bits(right, 9) + field_bits(0, 3))


def inland_chain(points: Sequence[tuple[int, int]], polygon: bool = False, scale: int = 0, link: int = 0
                 ) -> list[int]:
    """A polyline's or a polygon's points (Table 15-19), each a bearing in
    half degrees and a distance in 11 bits, up to four, the others "no
    point"."""
    bits = field_bits(4 if polygon else 3, 3) + field_bits(scale, 2)
    for angle, distance in list(points) + [(720, 0)] * (4 - len(points)):
        bits += field_bits(angle, 10) + field_bits(distance, 11)
    return bits + field_bits(link, 2) + field_bits(0, 5)


def inland_text(text: str) -> list[int]:
    """Fifteen characters of associated text (Table 15-20)."""
    return field_bits(5, 3) + text_bits(text, 15) + field_bits(0, 3)


def geographic_notice(mmsi: int, linkage: int, notice: int, sub_areas: Sequence[list[int]], month: int = 12,
                      day: int = 24, hour: int = 6, minute: int = 0, duration: int = 120, action: int = 0,
                      version: int = 0) -> list[int]:
    """Message 8 with DAC 200 and FI 42 (Table 15-12): its linkage ID,
    notice description, start, duration and action, then its sub-areas."""
    data = (field_bits(version, 3) + field_bits(0, 3) + field_bits(linkage, 10) + field_bits(notice, 7)
            + field_bits(month, 4) + field_bits(day, 5) + field_bits(hour, 5) + field_bits(minute, 6)
            + field_bits(duration, 18) + field_bits(action, 1) + field_bits(0, 2))
    for sub_area in sub_areas:
        data += sub_area
    return application(mmsi, 42, data, dac=200)


# Regional broadcasts, from IALA's collection of application specific messages: the Saint Lawrence Seaway's, a time
# tag its month, day, hour and minute, a position in thousandths of a minute, and the GLA's monitoring data.
Utc = tuple[int, int, int, int]
SEAWAY_TIME: Utc = (12, 24, 6, 0)


def seaway_time(utc: Utc) -> list[int]:
    """A Seaway time tag: 0, 0, 24 and 60 where not available."""
    month, day, hour, minute = utc
    return field_bits(month, 4) + field_bits(day, 5) + field_bits(hour, 5) + field_bits(minute, 6)


def seaway_station(station: str, latitude: float | None, longitude: float | None, utc: Utc = SEAWAY_TIME
                   ) -> list[int]:
    """A Seaway report's first 111 bits: its time tag, station ID and position."""
    return seaway_time(utc) + text_bits(station, 7) + position_bits(latitude, longitude, 60_000.0, 25)


def seaway_weather(station: str, latitude: float | None, longitude: float | None, wind: int = 1023,
                   gust: int = 1023, direction: int = 511, pressure: int = 16_383, air: int = -512, dew: int = -512,
                   visibility: int = 255, water: int = -512, utc: Utc = SEAWAY_TIME) -> list[int]:
    """A weather station report, 192 bits, each value in the table's
    steps, not available by default."""
    return (seaway_station(station, latitude, longitude, utc) + field_bits(wind, 10) + field_bits(gust, 10)
            + field_bits(direction, 9) + field_bits(pressure, 14) + field_bits(air, 10) + field_bits(dew, 10)
            + field_bits(visibility, 8) + field_bits(water, 10))


def seaway_wind(station: str, latitude: float | None, longitude: float | None, wind: int, gust: int, direction: int,
                utc: Utc = SEAWAY_TIME) -> list[int]:
    """A wind information report, 144 bits."""
    return (seaway_station(station, latitude, longitude, utc) + field_bits(wind, 10) + field_bits(gust, 10)
            + field_bits(direction, 9) + field_bits(0, 4))


def seaway_level(station: str, latitude: float | None, longitude: float | None, level_cm: int, kind: int = 0,
                 datum: int = 1, utc: Utc = SEAWAY_TIME) -> list[int]:
    """A water level report, 144 bits, its level in centimetres."""
    return (seaway_station(station, latitude, longitude, utc) + field_bits(kind, 1) + field_bits(level_cm, 16)
            + field_bits(datum, 2) + field_bits(0, 14))


def seaway_flow(station: str, latitude: float | None, longitude: float | None, flow: int, utc: Utc = SEAWAY_TIME
                ) -> list[int]:
    """A water flow report, 144 bits, its flow in cubic metres a second."""
    return seaway_station(station, latitude, longitude, utc) + field_bits(flow, 14) + field_bits(0, 19)


def seaway(mmsi: int, kind: int, reports: Sequence[list[int]], dac: int = 316, fi: int = 1) -> list[int]:
    """Message 8 with the Seaway's DAC and ``fi``: two reserved bits, the
    message's identifier, then its reports."""
    return application(mmsi, fi, field_bits(0, 2) + field_bits(kind, 6) + [bit for each in reports for bit in each],
                       dac=dac)


def lockage_order(mmsi: int, lock: str, latitude: float | None, longitude: float | None,
                  vessels: Sequence[tuple[str, int, Utc]], dac: int = 316) -> list[int]:
    """FI 2's lockage order: the lock, then each vessel's name, direction
    (1 up bound) and ETA."""
    data = seaway_time(SEAWAY_TIME) + text_bits(lock, 7) + position_bits(latitude, longitude, 60_000.0, 25)
    data += field_bits(0, 9)
    for name_, up, eta in vessels:
        data += text_bits(name_, 15) + field_bits(up, 1) + seaway_time(eta) + field_bits(0, 9)
    return seaway(mmsi, 1, [data], dac=dac, fi=2)


def lock_times(mmsi: int, vessel: str, last: str, ata: Utc, first: str, first_eta: Utc, second: str,
               second_eta: Utc, delay: str, dac: int = 316) -> list[int]:
    """FI 2's estimated lock times of one vessel, 366 bits."""
    data = (seaway_time(SEAWAY_TIME) + text_bits(vessel, 15) + text_bits(last, 7) + seaway_time(ata)
            + text_bits(first, 7) + seaway_time(first_eta) + text_bits(second, 7) + seaway_time(second_eta)
            + text_bits(delay, 7) + field_bits(0, 4))
    return seaway(mmsi, 2, [data], dac=dac, fi=2)


def seaway_version(mmsi: int, major: int, minor: int, dac: int = 316) -> list[int]:
    """FI 32's version message."""
    return seaway(mmsi, 1, [field_bits(major, 8) + field_bits(minor, 8) + field_bits(0, 8)], dac=dac, fi=32)


def aton_monitoring(mmsi: int, supply: int, external_1: int = 0, external_2: int = 0, racon: int = 0, light: int = 0,
                    alarm: int = 0, inputs: int = 0, off_position: int = 0, dac: int = 235) -> list[int]:
    """FI 10's monitoring data broadcast, the voltages in 0.05 V steps."""
    data = (field_bits(supply, 10) + field_bits(external_1, 10) + field_bits(external_2, 10) + field_bits(racon, 2)
            + field_bits(light, 2) + field_bits(alarm, 1) + field_bits(inputs, 8) + field_bits(off_position, 1)
            + field_bits(0, 4))
    return application(mmsi, 10, data, dac=dac)


# The US Coast Guard's messages, DAC 367, from their documents in IALA's collection, and Denmark's intended route.
def uscg_notice(mmsi: int, linkage: int, notice: int, sub_areas: Sequence[list[int]], month: int = 12,
                day: int = 24, hour: int = 6, minute: int = 0, duration: int = 120, action: int = 0,
                version: int = 2) -> list[int]:
    """The Geographic Notice (FI 22, Table 4): its version, linkage ID,
    notice, start, duration and action, then its sub-areas of 96 bits,
    laid out as ES-RIS's (Tables 5 to 10), their spare bits zero."""
    data = (field_bits(version, 6) + field_bits(linkage, 10) + field_bits(notice, 7) + field_bits(month, 4)
            + field_bits(day, 5) + field_bits(hour, 5) + field_bits(minute, 6) + field_bits(duration, 18)
            + field_bits(action, 1) + field_bits(0, 2))
    for sub_area in sub_areas:
        data += sub_area
    return application(mmsi, 22, data, dac=367)


def linked_text(mmsi: int, linkage: int, text: str, version: int = 1) -> list[int]:
    """The Linked Text (FI 29, Table 1): its version, linkage ID and text."""
    return application(mmsi, 29, field_bits(version, 6) + field_bits(linkage, 10) + text_bits(text, len(text)),
                       dac=367)


# The Environmental Message's reports that differ from FI 26's (Tables 11, 12 and 16 to 18), as ``coded`` writes them.
USCG_SENSOR_FIELDS = {
    5: tuple((name, width, not_available) for number in (1, 2) for name, width, not_available in (
        (f"north_{number}", 9, -256), (f"east_{number}", 9, -256), (f"up_{number}", 9, -256),
        (f"level_{number}", 9, 362))) + (("data", 3, 0), ("spare", 10, 0)),
    6: (("bearing", 9, 360),) + tuple((name, width, not_available) for number in (1, 2)
                                      for name, width, not_available in (
        (f"distance_{number}", 9, 362), (f"speed_{number}", 8, 247), (f"direction_{number}", 9, 360),
        (f"level_{number}", 9, 362))) + (("data", 3, 0), ("spare", 3, 0)),
    9: (("air_temperature", 11, -1024), ("temperature_data", 3, 0), ("precipitation", 2, 3), ("visibility", 8, 242),
        ("dew_point", 10, 701), ("dew_point_data", 3, 0), ("pressure", 9, 403), ("pressure_trend", 2, 3),
        ("pressure_data", 3, 0), ("salinity", 9, 511), ("spare", 25, 0)),
    10: (("air_draught", 13, 0), ("air_gap", 13, 0), ("trend", 2, 3), ("forecast", 13, 0), ("forecast_day", 5, 0),
         ("forecast_hour", 5, 24), ("forecast_minute", 6, 60), ("data", 3, 0), ("spare", 25, 0)),
    11: (("speed", 7, 122), ("gust", 7, 122), ("direction", 9, 360), ("averaging", 6, 0), ("data", 3, 0),
         ("forecast_speed", 7, 122), ("forecast_gust", 7, 122), ("forecast_direction", 9, 360),
         ("forecast_hour", 5, 24), ("forecast_minute", 6, 60), ("forecast_duration", 8, 0), ("spare", 11, 0)),
}


def uscg_sensor_report(kind: int, site: int, **codes: int) -> list[int]:
    """One of the Environmental Message's reports that differ from FI
    26's, its fields as ``codes`` gives them; the others are FI 26's,
    which ``sensor_report`` writes."""
    return sensor_report(kind, site, coded(USCG_SENSOR_FIELDS[kind], codes))


def uscg_site_location(site: int, latitude: float | None, longitude: float | None, altitude: int = 2002,
                       owner: int = 0, timeout: int = 0, version: int = 3) -> list[int]:
    """A site location report (Table 5): its version, position in
    ten-thousandths of a minute and signed altitude in 0.1 m steps."""
    return sensor_report(0, site, field_bits(version, 6) + position_bits(latitude, longitude, 600_000.0, 28)
                         + field_bits(4, 3) + field_bits(altitude, 12) + field_bits(owner, 4) + field_bits(timeout, 3)
                         + field_bits(0, 2))


def uscg_environmental(mmsi: int, reports: Sequence[list[int]]) -> list[int]:
    """The Environmental Message (FI 33, Table 3): its sensor reports."""
    return application(mmsi, 33, [bit for report in reports for bit in report], dac=367)


def waterway_header(linkage: int, kind: int, subtype: int) -> list[int]:
    """The Waterways Management message's linkage ID, type and subtype."""
    return field_bits(linkage, 10) + field_bits(kind, 4) + field_bits(subtype, 2)


def waterway_place(mmsi: int, linkage: int, kind: int, latitude: float | None, longitude: float | None,
                   name: str, version: int = 2) -> list[int]:
    """The Waterways Management message's place (subtype 1): its version,
    position, precision, orientation not available and description."""
    data = (waterway_header(linkage, kind, 1) + field_bits(version, 6) + position_bits(latitude, longitude)
            + field_bits(4, 3) + field_bits(360, 9) + text_bits(name, len(name)))
    return application(mmsi, 35, data, dac=367)


def waterway_vessels(mmsi: int, linkage: int, kind: int,
                     vessels: Sequence[tuple[int, tuple[int, int, int], int, int, int, int]]) -> list[int]:
    """The Waterways Management message's vessels (subtype 0): each its
    MMSI or what stands for one, day, hour and minute, state, chamber,
    direction (1 down) and lockage type."""
    data = waterway_header(linkage, kind, 0)
    for vessel, (day, hour, minute), state, chamber, direction, lockage in vessels:
        data += (field_bits(vessel, 30) + field_bits(day, 5) + field_bits(hour, 5) + field_bits(minute, 6)
                 + field_bits(state, 2) + field_bits(chamber, 3) + field_bits(direction, 1) + field_bits(lockage, 4))
    return application(mmsi, 35, data, dac=367)


def waterway_vessel_name(mmsi: int, linkage: int, kind: int, number: int, descriptor: int, name: str) -> list[int]:
    """The Waterways Management message's vessel name (subtype 2)."""
    data = waterway_header(linkage, kind, 2) + field_bits(number, 10) + field_bits(descriptor, 3)
    return application(mmsi, 35, data + text_bits(name, len(name)), dac=367)


# The Lock Status Report's fields after its navigation unit ID (Table 1), as ``coded`` writes them.
LOCK_STATUS_FIELDS = (
    ("hour", 5, 24), ("minute", 6, 60), ("status", 3, 0), ("stoppage", 4, 0), ("instructions", 6, 0),
    ("waiting_up", 4, 15), ("wait_up", 8, 242), ("waiting_down", 4, 15), ("wait_down", 8, 242), ("lockage", 8, 241),
    ("upper_pool", 12, 0), ("upper_trend", 8, -127), ("lower_pool", 12, 0), ("lower_trend", 8, -127),
    ("air_temperature", 11, -1024), ("water_temperature", 10, 601), ("weather", 4, 0),
    ("stoppage_month", 4, 0), ("stoppage_day", 5, 0), ("stoppage_hour", 5, 24), ("stoppage_minute", 6, 60),
    ("return_month", 4, 0), ("return_day", 5, 0), ("return_hour", 5, 24), ("return_minute", 6, 60))


def lock_status(mmsi: int, unit: str, place: str, linkage: int = 0, version: int = 0, dac: int = 366,
                **codes: int) -> list[int]:
    """The Lock Status Report (FI 19, Table 1), its 272 bits: its version,
    linkage ID, UN/LOCODE's last three characters and navigation unit ID,
    then its fields as ``codes`` gives them."""
    data = field_bits(version, 3) + field_bits(linkage, 10) + text_bits(place, 3) + text_bits(unit, 4)
    return application(mmsi, 19, data + coded(LOCK_STATUS_FIELDS, codes), dac=dac)


def intended_route(mmsi: int, waypoints: Sequence[tuple[float, float]], eta: Utc = SEAWAY_TIME,
                   duration: int = 120) -> list[int]:
    """Denmark's intended route (DAC 219, FI 1): the ETA at its next
    waypoint, its duration and its waypoints, latitude and longitude
    pairs in ten-thousandths of a minute, none cancelling it."""
    data = seaway_time(eta) + field_bits(duration, 18) + field_bits(len(waypoints), 5)
    for latitude, longitude in waypoints:
        data += position_bits(latitude, longitude)
    return application(mmsi, 1, data, dac=219)


# Tables 11.4 to 11.10: an area notice's sub-areas, 87 bits each, a position in thousandths of a minute, 181°
# and 91° where None, its precision the default, 4.
def circle(latitude: float | None, longitude: float | None, radius: int, scale: int = 0) -> list[int]:
    """A circle, or a point where ``radius`` is 0 (Table 11.5)."""
    return (field_bits(0, 3) + field_bits(scale, 2) + position_bits(latitude, longitude, 60_000.0, 25)
            + field_bits(4, 3) + field_bits(radius, 12) + field_bits(0, 18))


def rectangle(latitude: float, longitude: float, east: int, north: int, orientation: int = 0,
              scale: int = 0) -> list[int]:
    """A rectangle from its south-west corner (Table 11.6)."""
    return (field_bits(1, 3) + field_bits(scale, 2) + position_bits(latitude, longitude, 60_000.0, 25)
            + field_bits(4, 3) + field_bits(east, 8) + field_bits(north, 8) + field_bits(orientation, 9)
            + field_bits(0, 5))


def sector(latitude: float, longitude: float, radius: int, left: int, right: int, scale: int = 0) -> list[int]:
    """A sector, clockwise from its left boundary to its right (Table 11.7)."""
    return (field_bits(2, 3) + field_bits(scale, 2) + position_bits(latitude, longitude, 60_000.0, 25)
            + field_bits(4, 3) + field_bits(radius, 12) + field_bits(left, 9) + field_bits(right, 9))


def chain(points: Sequence[tuple[int, int]], polygon: bool = False, scale: int = 0, shape: int | None = None
          ) -> list[int]:
    """A polyline's or a polygon's points (Tables 11.8 and 11.9), each a
    bearing in half degrees and a distance, up to four, the others "no
    point"; ``shape`` another shape's code instead."""
    code = shape if shape is not None else 4 if polygon else 3
    bits = field_bits(code, 3) + field_bits(scale, 2)
    for angle, distance in list(points) + [(720, 0)] * (4 - len(points)):
        bits += field_bits(angle, 10) + field_bits(distance, 10)
    return bits + field_bits(0, 2)


def associated_text(text: str) -> list[int]:
    """Fourteen characters of associated text (Table 11.10)."""
    return field_bits(5, 3) + text_bits(text, 14)


def area_notice(mmsi: int, linkage: int, notice: int, sub_areas: Sequence[list[int]], month: int = 12,
                day: int = 24, hour: int = 6, minute: int = 0, duration: int = 120) -> list[int]:
    """Message 8 with DAC 1 and FI 22 (Table 11.1): its linkage ID, notice
    description, start and duration, then its sub-areas."""
    data = (field_bits(linkage, 10) + field_bits(notice, 7) + field_bits(month, 4) + field_bits(day, 5)
            + field_bits(hour, 5) + field_bits(minute, 6) + field_bits(duration, 18))
    for sub_area in sub_areas:
        data += sub_area
    return application(mmsi, 22, data)


def route(mmsi: int, linkage: int, waypoints: Sequence[tuple[float | None, float | None]], kind: int = 2,
          sender: int = 1, month: int = 12, day: int = 24, hour: int = 6, minute: int = 0, duration: int = 600,
          count: int | None = None) -> list[int]:
    """Message 8 with DAC 1 and FI 27 (Tables 13.1 and 13.3): its waypoints
    in ten-thousandths of a minute, 181° and 91° where None, their number
    ``count`` unless given."""
    data = (field_bits(linkage, 10) + field_bits(sender, 3) + field_bits(kind, 5) + field_bits(month, 4)
            + field_bits(day, 5) + field_bits(hour, 5) + field_bits(minute, 6) + field_bits(duration, 18)
            + field_bits(len(waypoints) if count is None else count, 5))
    for latitude, longitude in waypoints:
        data += position_bits(latitude, longitude, 600_000.0, 28)
    return application(mmsi, 27, data)


# Tables 12.7 to 12.15: each sensor report's 85 bits of data, as coded, the default where not given.
SENSOR_FIELDS = {
    2: (("speed", 7, 122), ("gust", 7, 122), ("direction", 9, 360), ("gust_direction", 9, 360), ("data", 3, 0),
        ("forecast_speed", 7, 122), ("forecast_gust", 7, 122), ("forecast_direction", 9, 360),
        ("forecast_day", 5, 0), ("forecast_hour", 5, 24), ("forecast_minute", 6, 60), ("forecast_duration", 8, 0),
        ("spare", 3, 0)),
    3: (("type", 1, 0), ("level", 16, -32_768), ("trend", 2, 3), ("datum", 5, 14), ("data", 3, 0),
        ("forecast_type", 1, 0), ("forecast_level", 16, -32_768), ("forecast_day", 5, 0), ("forecast_hour", 5, 24),
        ("forecast_minute", 6, 60), ("forecast_duration", 8, 0), ("spare", 17, 0)),
    4: tuple((name, width, not_available) for number in (1, 2, 3) for name, width, not_available in (
        (f"speed_{number}", 8, 247), (f"direction_{number}", 9, 360), (f"level_{number}", 9, 362)))
    + (("data", 3, 0), ("spare", 4, 0)),
    5: tuple((name, width, not_available) for number in (1, 2) for name, width, not_available in (
        (f"north_{number}", 8, 247), (f"east_{number}", 8, 247), (f"up_{number}", 8, 247),
        (f"level_{number}", 9, 362))) + (("data", 3, 0), ("spare", 16, 0)),
    6: tuple((name, width, not_available) for number in (1, 2) for name, width, not_available in (
        (f"bearing_{number}", 9, 360), (f"distance_{number}", 7, 122), (f"speed_{number}", 8, 247),
        (f"direction_{number}", 9, 360), (f"level_{number}", 9, 362))) + (("spare", 1, 0),),
    7: (("swell_height", 8, 247), ("swell_period", 6, 61), ("swell_direction", 9, 360), ("sea_state", 4, 13),
        ("swell_data", 3, 0), ("water_temperature", 10, 601), ("temperature_depth", 7, 122),
        ("temperature_data", 3, 0), ("wave_height", 8, 247), ("wave_period", 6, 61), ("wave_direction", 9, 360),
        ("wave_data", 3, 0), ("salinity", 9, 502)),
    8: (("water_temperature", 10, 602), ("conductivity", 10, 703), ("pressure", 16, 60_003), ("salinity", 9, 502),
        ("salinity_type", 2, 3), ("data", 3, 0), ("spare", 35, 0)),
    9: (("air_temperature", 11, -1024), ("temperature_data", 3, 0), ("precipitation", 2, 3), ("visibility", 8, 243),
        ("dew_point", 10, 501), ("dew_point_data", 3, 0), ("pressure", 9, 403), ("pressure_trend", 2, 3),
        ("pressure_data", 3, 0), ("salinity", 9, 511), ("spare", 25, 0)),
    10: (("air_draught", 13, 0), ("air_gap", 13, 0), ("trend", 2, 3), ("forecast", 13, 0), ("forecast_day", 5, 0),
         ("forecast_hour", 5, 24), ("forecast_minute", 6, 60), ("spare", 28, 0)),
}


def sensor_report(kind: int, site: int, body: Sequence[int] = (), day: int = 24, hour: int = 6, minute: int = 0,
                  **codes: int) -> list[int]:
    """A sensor report (Table 12.3): its type, time and site, then its 85
    bits, ``body`` where given, else its table's fields as ``codes``
    gives them."""
    body = list(body) if body else coded(SENSOR_FIELDS[kind], codes)
    if len(body) != 85:
        raise ValueError(f"a sensor report's data is 85 bits, not {len(body)}")
    return (field_bits(kind, 4) + field_bits(day, 5) + field_bits(hour, 5) + field_bits(minute, 6)
            + field_bits(site, 7) + body)


def site_location(site: int, latitude: float | None, longitude: float | None, altitude: int = 2002, owner: int = 0,
                  timeout: int = 0) -> list[int]:
    """A site location report (Table 12.5), its position in
    ten-thousandths of a minute."""
    return sensor_report(0, site, position_bits(latitude, longitude, 600_000.0, 28) + field_bits(altitude, 11)
                         + field_bits(owner, 4) + field_bits(timeout, 3) + field_bits(0, 12))


def station_id(site: int, name: str) -> list[int]:
    """A station ID report (Table 12.6)."""
    return sensor_report(1, site, text_bits(name, 14) + field_bits(0, 1))


def environmental(mmsi: int, reports: Sequence[list[int]]) -> list[int]:
    """Message 8 with DAC 1 and FI 26 (Table 12.1): its sensor reports."""
    return application(mmsi, 26, [bit for report in reports for bit in report])


def payload(bits: Sequence[int]) -> bytes:
    """A message's bits grouped in bytes from its first, the last byte's
    unused bits zero (Annex 2, A2-3.3.7)."""
    padded = list(bits) + [0] * (-len(bits) % 8)
    return bytes(int("".join(map(str, padded[index:index + 8])), 2) for index in range(0, len(padded), 8))


# The packet.

def air_order(data: bytes) -> list[int]:
    """``data``'s bits as they go on the air: each byte least significant
    bit first."""
    return [(byte >> shift) & 1 for byte in data for shift in range(8)]


def fcs(bits: Sequence[int]) -> list[int]:
    """The FCS of the data's bits in their order on the air, bit after bit:
    the register preset to ones, complemented at the end, sent from its
    least significant bit."""
    register = 0xFFFF
    for bit in bits:
        if (register ^ bit) & 1:
            register = (register >> 1) ^ POLYNOMIAL
        else:
            register >>= 1
    register ^= 0xFFFF
    return [(register >> shift) & 1 for shift in range(16)]


def stuffed(bits: Sequence[int]) -> list[int]:
    """``bits`` with a zero after any five ones."""
    out: list[int] = []
    ones = 0
    for bit in bits:
        out.append(bit)
        ones = ones + 1 if bit else 0
        if ones == 5:
            out.append(0)
            ones = 0
    return out


def packet(message: Sequence[int], training_first: int = 0) -> list[int]:
    """What the air carries of ``message``: ramp up, training sequence,
    start flag, data and FCS stuffed, end flag, and the bits that the
    power's ramp down covers."""
    data = air_order(payload(message))
    training = [(training_first + index) % 2 for index in range(TRAINING_BITS)]
    return ([0] * RAMP_BITS + training + list(FLAG) + stuffed(data + fcs(data)) + list(FLAG)
            + [0] * TAIL_BITS)


def nrzi(bits: Sequence[int], level: int = 1) -> list[int]:
    """``bits`` as levels, +1 or -1: a zero changes the level, a one keeps it."""
    levels = []
    for bit in bits:
        if bit == 0:
            level = -level
        levels.append(level)
    return levels


def erf(x: np.ndarray) -> np.ndarray:
    """The error function, Abramowitz and Stegun's 7.1.26 (error under
    1.5e-7)."""
    sign = np.sign(x)
    x = np.abs(x)
    t = 1.0 / (1.0 + 0.3275911 * x)
    poly = t * (0.254829592 + t * (-0.284496736 + t * (1.421413741 + t * (-1.453152027 + t * 1.061405429))))
    return sign * (1.0 - poly * np.exp(-x * x))


def gaussian_pulse(bt: float = BT) -> np.ndarray:
    """A rectangular bit through the Gaussian filter of ``bt``, on the grid
    of ``SAMPLES_PER_BIT`` a bit, over ``GAUSSIAN_SPAN`` bits on either side
    of its centre: 1 where the filter's integral holds the whole bit."""
    t = (np.arange(-GAUSSIAN_SPAN * SAMPLES_PER_BIT, GAUSSIAN_SPAN * SAMPLES_PER_BIT + 1)
         / SAMPLES_PER_BIT)
    k = 2 * math.pi * bt / math.sqrt(math.log(2))
    return 0.5 * (erf(k * (t + 0.5) / math.sqrt(2)) - erf(k * (t - 0.5) / math.sqrt(2)))


def gmsk(levels: Sequence[int], rate_hz: float, delay_s: float = 0.0, clock_ppm: float = 0.0) -> np.ndarray:
    """The phase, in radians, at each sample at ``rate_hz`` of ``levels``
    sent at 9,600 bit/s off by ``clock_ppm``, the first bit's start
    ``delay_s`` after the first sample; each level's frequency is
    DEVIATION_HZ times its Gaussian-filtered pulse."""
    grid = np.zeros(len(levels) * SAMPLES_PER_BIT + 2 * GAUSSIAN_SPAN * SAMPLES_PER_BIT + 1)
    centres = np.arange(len(levels)) * SAMPLES_PER_BIT + SAMPLES_PER_BIT // 2
    grid[centres] = levels
    frequency = DEVIATION_HZ * np.convolve(grid, gaussian_pulse())[:len(grid)]
    bit_s = 1.0 / (BAUD * (1.0 + clock_ppm * 1e-6))
    step_s = bit_s / SAMPLES_PER_BIT
    phase = np.concatenate(([0.0], 2 * math.pi * np.cumsum(frequency) * step_s))
    # The grid's point i holds the frequency from i * step to (i + 1) * step, the pulse's span before the first bit.
    count = math.ceil((delay_s + len(levels) * bit_s) * rate_hz)
    times = np.arange(count) / rate_hz - delay_s + GAUSSIAN_SPAN * bit_s
    return np.interp(times / step_s, np.arange(len(phase)), phase)


@dataclass
class Transmission:
    """A message sent: its bits, from ``start`` (in samples of its scene),
    on ``channel`` "A" or "B", at ``level_db`` of C/N, ``offset_hz`` from
    its channel's frequency."""

    message: list[int]
    channel: str
    start: int
    level_db: float
    offset_hz: float
    delay_s: float = 0.0
    clock_ppm: float = 0.0
    training_first: int = 0
    _bits: list[int] = field(default_factory=list, repr=False, compare=False)

    @property
    def data(self) -> bytes:
        return payload(self.message)

    def bits(self) -> list[int]:
        """What the air carries, made once."""
        if not self._bits:
            self._bits = packet(self.message, self.training_first)
        return self._bits

    def length(self, rate_hz: float) -> int:
        bit_s = 1.0 / (BAUD * (1.0 + self.clock_ppm * 1e-6))
        return math.ceil((self.delay_s + len(self.bits()) * bit_s) * rate_hz)

    def end(self, rate_hz: float) -> int:
        return self.start + self.length(rate_hz)

    def samples(self, rate_hz: float) -> np.ndarray:
        """Its complex samples at its level and frequency within the
        scene, the power ramped up over the ramp's bits and down over the
        tail's."""
        bits = self.bits()
        phase = gmsk(nrzi(bits), rate_hz, self.delay_s, self.clock_ppm)
        count = len(phase)
        shift = CHANNELS_HZ[self.channel] + self.offset_hz
        phase = phase + 2 * math.pi * shift * np.arange(count) / rate_hz
        bit_s = 1.0 / (BAUD * (1.0 + self.clock_ppm * 1e-6))
        elapsed = np.arange(count) / rate_hz - self.delay_s
        ramp_s = RAMP_BITS * bit_s
        up = np.clip(elapsed / ramp_s, 0.0, 1.0)
        down = np.clip((len(bits) * bit_s - elapsed) / (TAIL_BITS * bit_s), 0.0, 1.0)
        envelope = np.sin(0.5 * math.pi * np.minimum(up, down)) ** 2
        amplitude = math.sqrt(10 ** (self.level_db / 10) * NOISE_DENSITY * NOISE_BANDWIDTH_HZ)
        return (amplitude * envelope * np.exp(1j * phase)).astype(np.complex64)


@dataclass
class Scene:
    """Transmissions over white noise of ``NOISE_DENSITY``, as complex
    samples at ``rate_hz`` centred between AIS 1 and AIS 2; the noise of
    each block comes from ``seed`` and the block's start, so that a block
    is the same whenever it is asked."""

    rate_hz: float
    transmissions: list[Transmission]
    seed: int = 0
    end: int = 0
    _cache: dict[int, np.ndarray] = field(default_factory=dict, repr=False)

    def block(self, start: int, count: int, noise: bool = True) -> np.ndarray:
        """Samples ``start`` to ``start + count``."""
        rng = np.random.default_rng((self.seed, start))
        if noise:
            sigma = math.sqrt(NOISE_DENSITY * self.rate_hz / 2)
            samples = (rng.normal(0.0, sigma, count) + 1j * rng.normal(0.0, sigma, count)).astype(np.complex64)
        else:
            samples = np.zeros(count, np.complex64)
        for index, each in enumerate(self.transmissions):
            low, high = each.start, each.end(self.rate_hz)
            if high <= start or low >= start + count:
                continue
            if index not in self._cache:
                if len(self._cache) > 8:
                    self._cache.pop(next(iter(self._cache)))
                self._cache[index] = each.samples(self.rate_hz)
            wave = self._cache[index]
            first, last = max(low, start), min(high, start + count)
            samples[first - start:last - start] += wave[first - low:last - low]
        return samples


# Fictitious vessels.

def mmsi(rng: np.random.Generator) -> int:
    """A fictitious ship's MMSI: MID 200, which no country has."""
    return MID * 1_000_000 + int(rng.integers(0, 1_000_000))


def sea(rng: np.random.Generator) -> tuple[float, float]:
    """A position far out at sea, in the South Pacific."""
    return float(rng.uniform(-40.0, -20.0)), float(rng.uniform(-140.0, -100.0))


def name(rng: np.random.Generator) -> str:
    return "TEST " + "".join(rng.choice(list(LETTERS), int(rng.integers(3, 12))))


def message(rng: np.random.Generator) -> list[int]:
    """A fictitious vessel's message: a class A position (1, 2 or 3) most
    often, a class B position (18), or static and voyage data (5)."""
    draw = rng.random()
    vessel = mmsi(rng)
    latitude, longitude = sea(rng)
    if draw < 0.6:
        return position_report(vessel, latitude, longitude, float(rng.uniform(0, 30)), float(rng.uniform(0, 359.9)),
                                int(rng.integers(0, 360)), int(rng.integers(0, 9)), int(rng.integers(1, 4)),
                                int(rng.integers(0, 60)))
    if draw < 0.85:
        return class_b_position(vessel, latitude, longitude, float(rng.uniform(0, 15)), float(rng.uniform(0, 359.9)),
                                511, int(rng.integers(0, 60)))
    return static_voyage(vessel, name(rng), f"Q{''.join(rng.choice(list(LETTERS), 4))}", "NOWHERE AT SEA",
                         int(rng.integers(20, 100)))


def _sent(rng: np.random.Generator, bits: list[int], channel: str, start: int, level_db: float, rate_hz: float,
          offset_hz: float) -> Transmission:
    return Transmission(bits, channel, start, level_db, float(rng.uniform(-offset_hz, offset_hz)),
                        float(rng.uniform(0, 1 / rate_hz)), float(rng.uniform(-CLOCK_PPM, CLOCK_PPM)),
                        int(rng.integers(0, 2)))


def alone(rate_hz: float, count: int, seed: int, levels: Sequence[float] = LEVELS_DB,
          offset_hz: float = OFFSET_HZ) -> Scene:
    """``count`` messages at each level on each channel, every other slot
    on both channels at once, each level in turn; a two-slot message
    taking the slot between."""
    rng = np.random.default_rng(seed)
    transmissions = []
    slot = 0
    for number in range(count * len(levels)):
        level = levels[number % len(levels)]
        width = 1
        for channel in CHANNELS_HZ:
            bits = message(rng)
            transmissions.append(_sent(rng, bits, channel, round((slot + 1) * SLOT_S * rate_hz), level, rate_hz,
                                       offset_hz))
            width = max(width, 1 + (len(bits) > 168))
        slot += width + 1
    return Scene(rate_hz, transmissions, seed, round((slot + 2) * SLOT_S * rate_hz))


def busy(rate_hz: float, per_s: float, seconds: float, seed: int, levels: Sequence[float] = LEVELS_DB[2:],
         offset_hz: float = OFFSET_HZ) -> Scene:
    """``per_s`` messages a second across both channels for ``seconds``,
    each in a free slot drawn at random on its channel, at levels drawn
    among ``levels``."""
    rng = np.random.default_rng(seed)
    slots = int(seconds / SLOT_S)
    per_channel = min(int(round(per_s * seconds / len(CHANNELS_HZ))), slots // 3)
    transmissions = []
    for channel in CHANNELS_HZ:
        taken: set[int] = set()
        sent = 0
        for start_slot in (int(each) for each in rng.permutation(slots - 2)):
            if sent >= per_channel:
                break
            bits = message(rng)
            wanted = set(range(start_slot, start_slot + 1 + (len(bits) > 168)))
            if wanted & taken:
                continue
            taken |= wanted
            transmissions.append(_sent(rng, bits, channel, round(start_slot * SLOT_S * rate_hz),
                                       float(rng.choice(levels)), rate_hz, offset_hz))
            sent += 1
    transmissions.sort(key=lambda each: each.start)
    return Scene(rate_hz, transmissions, seed, round(slots * SLOT_S * rate_hz))


def quiet(rate_hz: float, seconds: float, seed: int) -> Scene:
    """Noise alone."""
    return Scene(rate_hz, [], seed, round(seconds * rate_hz))


# The fake rtl_tcp's stations.

FLEET_LEVEL_DB = 20.0
FLEET_INTERVAL_S = 0.4


def fleet() -> list[tuple[list[int], str]]:
    """What a few fictitious stations send, each message and its channel,
    far out at sea: a class A ship, its position and its static data; a
    class B yacht, its position and both parts of its static data; a base
    station, and an area notice that it sends, a circle of 3 km among
    them; an aid to navigation; a SAR aircraft."""
    ship, yacht, base, aid, aircraft = 200_000_101, 200_000_102, 2_000_103, 992_000_104, 111_200_105
    return [
        (position_report(ship, -30.5, -120.25, 12.3, 45.0, 46, status=0), "A"),
        (static_voyage(ship, "TEST ALBATROSS", "QTEST1", "NOWHERE AT SEA"), "B"),
        (class_b_position(yacht, -30.52, -120.21, 5.4, 210.0, 211), "A"),
        (static_data_a(yacht, "TEST PETREL"), "B"),
        (static_data_b(yacht, "QTEST2"), "A"),
        (base_station(base, -30.4, -120.3, (2026, 12, 15, 12, 0, 0)), "B"),
        (aid_to_navigation(aid, -30.45, -120.27, "TEST BUOY", aton_type=25), "A"),
        (sar_aircraft(aircraft, -30.6, -120.1, 450, 120, 300.0), "B"),
        (area_notice(base, 1, 10, [circle(-30.48, -120.18, 300, scale=1)]), "A"),
    ]


class Fleet:
    """``fleet``'s messages sent one after another, one every
    ``interval_s`` from time 0, round and round, each at ``level_db`` of
    C/N in 25 kHz, as the fake rtl_tcp's ``sky`` takes them
    (tests/fakes.py): their ``samples`` alone for a span of time, at a
    rate and an offset of the two channels' middle, over a noise whose
    RMS the caller gives. ``sent`` are the messages' data, the same every
    round."""

    def __init__(self, interval_s: float = FLEET_INTERVAL_S, level_db: float = FLEET_LEVEL_DB) -> None:
        self._messages = fleet()
        self.sent = [(channel, payload(bits)) for bits, channel in self._messages]
        self._interval_s = interval_s
        self._level_db = level_db
        self._waves: dict[tuple[int, float, float], np.ndarray] = {}    # each message's unit wave, the latest few

    def _wave(self, index: int, rate_hz: float, offset_hz: float) -> np.ndarray:
        key = (index, rate_hz, offset_hz)
        if key not in self._waves:
            if len(self._waves) > 2 * len(self._messages):
                self._waves.clear()
            bits, channel = self._messages[index]
            sent = Transmission(bits, channel, 0, 0.0, offset_hz)
            # Of amplitude 1: a level of 0 dB's amplitude divided out.
            self._waves[key] = sent.samples(rate_hz) / math.sqrt(NOISE_DENSITY * NOISE_BANDWIDTH_HZ)
        return self._waves[key]

    def samples(self, start_s: float, rate_hz: float, count: int, noise_rms: float,
                offset_hz: float = 0.0) -> np.ndarray:
        out = np.zeros(count, np.complex64)
        amplitude = math.sqrt(10 ** (self._level_db / 10) * noise_rms ** 2 / rate_hz * NOISE_BANDWIDTH_HZ)
        end_s = start_s + count / rate_hz
        for number in range(max(0, math.floor(start_s / self._interval_s) - 1),
                            math.floor(end_s / self._interval_s) + 1):
            wave = self._wave(number % len(self._messages), rate_hz, offset_hz)
            first = round((number * self._interval_s - start_s) * rate_hz)
            begin, end = max(first, 0), min(first + len(wave), count)
            if begin < end:
                out[begin:end] += amplitude * wave[begin - first:end - first]
        return out
