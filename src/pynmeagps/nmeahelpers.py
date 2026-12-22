"""
Collection of NMEA helper methods which can be used
outside the NMEAMessage or NMEAReader classes

Created on 04 Mar 2021

:author: semuadmin (Steve Smith)
:copyright: semuadmin © 2021
:license: BSD 3-Clause
"""

# pylint: disable=invalid-name

import re
from datetime import date, datetime, time, timedelta, timezone
from functools import reduce
from math import acos, asin, atan2, cos, pi, sin, sqrt
from operator import xor
from types import NoneType
from typing import Literal

import pynmeagps.exceptions as nme
from pynmeagps.nmeatypes_core import (
    BDS,
    DM,
    DT,
    DTL,
    EPOCH0_BEIDOU,
    EPOCH0_GAL,
    EPOCH0_GPS,
    EPOCH0_IRN,
    GAL,
    GPS,
    IRN,
    LA,
    LN,
    NMEA_MSGIDS,
    NMEA_MSGIDS_PROP,
    QZS,
    SBA,
    WGS84,
    WGS84_FLATTENING,
    WGS84_SMAJ_AXIS,
)

KNOTSCONV = {"MS": 0.5144447324, "FS": 1.68781084, "MPH": 1.15078, "KMPH": 1.852001}
LEAPS0 = datetime(1900, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
LEAPSECONDS = [
    (2272060800, 10),  # 1 Jan 1972
    (2287785600, 11),  # 1 Jul 1972
    (2303683200, 12),  # 1 Jan 1973
    (2335219200, 13),  # 1 Jan 1974
    (2366755200, 14),  # 1 Jan 1975
    (2398291200, 15),  # 1 Jan 1976
    (2429913600, 16),  # 1 Jan 1977
    (2461449600, 17),  # 1 Jan 1978
    (2492985600, 18),  # 1 Jan 1979
    (2524521600, 19),  # 1 Jan 1980
    (2571782400, 20),  # 1 Jul 1981
    (2603318400, 21),  # 1 Jul 1982
    (2634854400, 22),  # 1 Jul 1983
    (2698012800, 23),  # 1 Jul 1985
    (2776982400, 24),  # 1 Jan 1988
    (2840140800, 25),  # 1 Jan 1990
    (2871676800, 26),  # 1 Jan 1991
    (2918937600, 27),  # 1 Jul 1992
    (2950473600, 28),  # 1 Jul 1993
    (2982009600, 29),  # 1 Jul 1994
    (3029443200, 30),  # 1 Jan 1996
    (3076704000, 31),  # 1 Jul 1997
    (3124137600, 32),  # 1 Jan 1999
    (3345062400, 33),  # 1 Jan 2006
    (3439756800, 34),  # 1 Jan 2009
    (3550089600, 35),  # 1 Jul 2012
    (3644697600, 36),  # 1 Jul 2015
    (3692217600, 37),  # 1 Jan 2017
]
"""
Leapsecond reference table from NTC - Updated through IERS Bulletin C69
https://hpiers.obspm.fr/iers/bul/bulc/ntp/leap-seconds.list
File expires on 28 June 2027
"""
WEEK_MS = 604_800_000
# gnss: (base epoch, week number rollover)
GNSS_WEEKS = {
    GPS: (EPOCH0_GPS, 1024),
    QZS: (EPOCH0_GPS, 1024),
    SBA: (EPOCH0_GPS, 1024),
    GAL: (EPOCH0_GAL, 4096),
    BDS: (EPOCH0_BEIDOU, 8192),
    IRN: (EPOCH0_IRN, 1024),
}


def area(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
    radius: float = WGS84_SMAJ_AXIS / 1000,
) -> float:
    """
    Calculate spherical area bounded by two coordinates.

    :param float lat1: lat1
    :param float lon1: lon1
    :param float lat2: lat2
    :param float lon2: lon2
    :param float radius: radius in km (Earth = 6378.137 km)
    :return: area in km²
    :rtype: float
    """

    phi1, phi2 = [c * pi / 180 for c in (lat1, lat2)]
    return pow(radius, 2) * pi * abs(sin(phi1) - sin(phi2)) * abs(lon1 - lon2) / 180


def bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Calculate bearing between two coordinates.

    :param float lat1: lat1
    :param float lon1: lon1
    :param float lat2: lat2
    :param float lon2: lon2
    :return: bearing in degrees
    :rtype: float
    """

    phi1, lambda1, phi2, lambda2 = [c * pi / 180 for c in (lat1, lon1, lat2, lon2)]
    y = sin(lambda2 - lambda1) * cos(phi2)
    x = cos(phi1) * sin(phi2) - sin(phi1) * cos(phi2) * cos(lambda2 - lambda1)
    theta = atan2(y, x)
    brng = (theta * 180 / pi + 360) % 360

    return brng


def calc_checksum(content: str) -> str:
    """
    Calculate checksum for raw NMEA message.

    :param str content: NMEA message content (everything except checksum)
    :return: checksum as hex string
    :rtype: str
    """

    if content.isascii():  # fast path: C-level iteration over bytes
        return f"{reduce(xor, content.encode(), 0):02X}"
    cksum = 0
    for sub in content:
        cksum ^= ord(sub)
    return f"{cksum:02X}"


def date2str(dat: date, form: Literal["DT", "DTL", "DM"] = DT) -> str:
    """
    Convert datetime.date to NMEA formatted string.

    :param date dat: date
    :param Literal["DT","DTL","DM"] form: date format DT = ddmmyy, DTL = ddmmyyyy,
        DM = mmddyy (DT)
    :return: NMEA formatted date string
    :rtype: str
    """

    try:
        if form == DM:
            dform = "%m%d%y"
        elif form == DTL:
            dform = "%d%m%Y"
        else:
            dform = "%d%m%y"
        return dat.strftime(dform)
    except (AttributeError, TypeError, ValueError):
        return ""


def date2utc(dates: str, form: Literal["DT", "DTL", "DM"] = DT) -> date | str:
    """
    Convert NMEA Date to UTC datetime.

    :param str dates: NMEA date
    :param Literal["DT","DTL","DM"] form: date format DT = ddmmyy, DTL = ddmmyyyy,
        DM = mmddyy (DT)
    :return: UTC date YYyy:mm:dd or "" if invalid
    :rtype: datetime.date | str
    """

    try:
        if len(dates) == 6 and dates.isdigit() and dates.isascii():
            a, b, c = int(dates[0:2]), int(dates[2:4]), int(dates[4:6])
            yr = 1900 + c if c >= 69 else 2000 + c  # same pivot as %y
            if form == "DM":
                return date(yr, a, b)
            if form != "DTL":
                return date(yr, b, a)
        if form == "DM":
            dform = "%m%d%y"
        elif form == "DTL":
            dform = "%d%m%Y"
        else:
            dform = "%d%m%y"
        utc = datetime.strptime(dates, dform)
        return utc.date()
    except (TypeError, ValueError):
        return ""


def ddd2dmm(degrees: float, att: Literal["LA", "LN"], hpmode: bool = False) -> str:
    """
    Convert decimal degrees to native NMEA degrees decimal
    minutes string (NB: standard NMEA only supports 5dp
    minutes precision - a high precision mode offers 7dp
    precision but this may not be accepted by all NMEA parsers).

    :param float degrees: degrees
    :param Literal["LA","LN"] att: 'LA' (lat) or 'LN' (lon)
    :param bool hpmode: high precision mode (7dp rather than 5dp)
    :return: degrees as (d)ddmm.mmmmm(mm) formatted string
    :rtype: str

    """

    try:
        degrees = abs(degrees)
        degrees, minutes = divmod(degrees * 60, 60)
        degrees = int(degrees * 100)
        if hpmode:
            if att == LA:
                dmm = f"{degrees + minutes:.7f}".zfill(12)
            else:  # LN
                dmm = f"{degrees + minutes:.7f}".zfill(13)
        else:
            if att == LA:
                dmm = f"{degrees + minutes:.5f}".zfill(10)
            else:  # LN
                dmm = f"{degrees + minutes:.5f}".zfill(11)
        return dmm
    except (TypeError, ValueError):
        return ""


def deg2dmm(degrees: float, att: Literal["LA", "LN"]) -> str:
    """
    Convert decimal degrees to degrees decimal minutes string
    e.g. '51°20.76′S'.

    :param float degrees: degrees
    :param Literal["LA","LN"] att: 'LA' (lat) or 'LN' (lon)
    :return: degrees as dm.m formatted string
    :rtype: str

    """

    try:
        negative = degrees < 0
        degrees = abs(degrees)
        degrees, minutes = divmod(degrees * 60, 60)
        if negative:
            sfx = "S" if att == LA else "W"
        else:
            sfx = "N" if att == LA else "E"
        return f"{int(degrees)}\u00b0{round(minutes,7)}\u2032{sfx}"
    except (TypeError, ValueError):
        return ""


def deg2dms(degrees: float, att: Literal["LA", "LN"]) -> str:
    """
    Convert decimal degrees to degrees minutes seconds string
    e.g. '51°20′45.6″N'

    :param float degrees: degrees
    :param Literal["LA","LN"] att: 'LA' (lat) or 'LN' (lon)
    :return: degrees as d.m.s formatted string
    :rtype: str

    """

    try:
        negative = degrees < 0
        degrees = abs(degrees)
        minutes, seconds = divmod(degrees * 3600, 60)
        degrees, minutes = divmod(minutes, 60)
        if negative:
            sfx = "S" if att == LA else "W"
        else:
            sfx = "N" if att == LA else "E"
        return f"{int(degrees)}\u00b0{int(minutes)}\u2032{round(seconds,5)}\u2033{sfx}"
    except (TypeError, ValueError):
        return ""


def dmm2ddd(pos: str) -> float | str:
    """
    Convert NMEA lat/lon string to (unsigned) decimal degrees.

    :param str pos: (d)ddmm.mmmmm
    :return: pos as decimal degrees, or "" if invalid
    :rtype: float | str

    """

    try:
        dp = pos.find(".")
        if dp < 4:
            raise ValueError()
        posdeg = abs(float(pos[0 : dp - 2]))
        posmin = float(pos[dp - 2 :])
        return round((posdeg + posmin / 60), 10)
    except (TypeError, ValueError):
        return ""


def dms2deg(
    dmsstr: str,
    rnd: int = 7,
) -> float:
    """
    Convert degrees, minutes, seconds string to decimal degrees.

    Expects degrees and (optional) minutes and seconds to be delimited by
    non-numeric char, e.g.

    '51°20′45.6″N' -> 51.346

    '51°30.0′' -> 51.5

    :param str dmsstr: d,m,s string
    :param int rnd: decimal places (7)
    :return: degrees as d.dd
    :rtype: float
    :raises: ValueError if invalid dms string format
    """

    dmsstr = dmsstr.replace(" ", "")
    if (
        re.match(
            r"^([\d.]+[^\d.]{1}){1}([\d.]+[^\d.]{1})?([\d.]+[^\d.]{1})?[NSEW]?$", dmsstr
        )
        is None
    ):
        raise ValueError(f"Invalid dms string format {dmsstr}")

    sign = -1 if dmsstr.find("S") >= 0 or dmsstr.find("W") >= 0 else 1
    dms = re.split(r"[^\d.]", dmsstr, maxsplit=3)
    ddd = 0.0
    for x in range(len(dms) - 1):
        ddd += 0.0 if dms[x] == "" else float(dms[x]) / pow(60, x)
    return round(ddd * sign, rnd)


def ecef2llh(
    x: float,
    y: float,
    z: float,
    a: float = WGS84_SMAJ_AXIS,
    f: float = WGS84_FLATTENING,
) -> tuple[float, float, float]:
    """
    Convert ECEF coordinates to geodetic (LLH) using Olson algorithm.

    Olson, D. K. (1996). Converting Earth-Centered, Earth-Fixed Coordinates to
    Geodetic Coordinates. IEEE Transactions on Aerospace and Electronic Systems,
    32(1), 473-476. https://doi.org/10.1109/7.481290

    :param float x: X coordinate
    :param float y: Y coordinate
    :param float z: Z coordinate
    :param float a: semi-major axis (6378137.0 for WGS84)
    :param float f: flattening (298.257223563 for WGS84)
    :return: lat, lon, hae
    :rtype: tuple[float, float, float]
    """
    # pylint: disable=too-many-locals

    # commented default values are for WGS84 spheroid
    f = 1 / f
    e2 = f * (2 - f)  # 6.6943799901377997e-3
    a1 = a * e2  # 4.2697672707157535e4
    a2 = a1 * a1  # 1.8230912546075455e9
    a3 = a1 * e2 / 2  # 1.8230912546075455e9
    a4 = 2.5 * a2  # 4.5577281365188637e9
    a5 = a1 + a3  # 4.2840589930055659e4
    a6 = 1 - e2  # 9.9330562000986220e-1
    zp = abs(z)
    w2 = x * x + y * y
    w = sqrt(w2)
    z2 = z * z
    r2 = w2 + z2
    r = sqrt(r2)

    # algorithm inaccurate near Earth's core
    # so nominal value returned
    if r < 100000.0:
        return 0.0, 0.0, -1.0e7

    lon = atan2(y, x)
    s2 = z2 / r2
    c2 = w2 / r2
    u = a2 / r
    v = a3 - a4 / r
    if c2 > 0.3:
        s = (zp / r) * (1.0 + c2 * (a1 + u + s2 * v) / r)
        lat = asin(s)
        ss = s * s
        c = sqrt(1.0 - ss)
    else:
        c = (w / r) * (1.0 - s2 * (a5 - u - c2 * v) / r)
        lat = acos(c)
        ss = 1.0 - c * c
        s = sqrt(ss)
    g = 1.0 - e2 * ss
    rg = a / sqrt(g)
    rf = a6 * rg
    u = w - rg * c
    v = zp - rf * s
    f = c * u + s * v
    m = c * v - s * u
    p = m / (rf / g + f)
    lat = lat + p
    hae = f + m * p / 2.0
    if z < 0.0:
        lat = -lat

    lat, lon = [c * 180 / pi for c in (lat, lon)]
    return lat, lon, hae


def generate_checksum(talker: str, msgID: str, payload: list) -> str:
    """
    Generate checksum for new NMEA message.

    :param str talker: talker e.g. "GN"
    :param str msgID: msgID e.g. "GLL"
    :param list payload: payload as list
    :return: checksum as hex string
    :rtype: str
    """

    content = talker + msgID
    for field in payload:
        content += f",{field}"
    return calc_checksum(content)


def get_parts(message: object) -> tuple[str, str, str, list, str]:
    """
    Get content, talker, msgid, payload and checksum of raw NMEA message.

    :param object message: entire message as bytes or string
    :return: tuple of (content, talker, msgID, payload as list, checksum)
    :rtype: tuple[str, str, str, list, str]
    :raises: NMEAMessageError (if message is badly formed)
    """

    try:
        if isinstance(message, bytes):
            message = message.decode("utf-8")
        content, cksum = message.strip("$\r\n").split("*", 1)
        hdr, *payload = content.split(",")
        s = 1 if hdr[:1] == "P" else 2
        talker, msgid = hdr[:s], hdr[s:]
        return content, talker, msgid, payload, cksum
    except Exception as err:
        raise nme.NMEAMessageError(f"Badly formed message {message}") from err


def groupsize(**kwargs) -> int:
    """
    Get number of grouped items in generated payload arguments.
    e.g. {svid_01=7, svid_02=8, svid_03=24} -> 3

    :param dict kwargs: payload arguments
    :return: group size
    :rtype: int
    """

    idx = 0
    for a in kwargs:
        ai = a.split("_", 1)
        if len(ai) > 1:
            idx = max(idx, int(ai[1]))
    return idx


def haversine(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
    radius: float = WGS84_SMAJ_AXIS / 1000,
) -> float:
    """
    Calculate spherical distance in km between two coordinates using haversine formula.

    NB suitable for coordinates greater than around 50m apart. For
    smaller separations, use the planar approximation formula.

    :param float lat1: lat1
    :param float lon1: lon1
    :param float lat2: lat2
    :param float lon2: lon2
    :param float radius: radius in km (Earth = 6378.137 km)
    :return: spherical distance in km
    :rtype: float
    """

    phi1, lambda1, phi2, lambda2 = [c * pi / 180 for c in (lat1, lon1, lat2, lon2)]
    dist = radius * acos(
        cos(phi2 - phi1) - cos(phi1) * cos(phi2) * (1 - cos(lambda2 - lambda1))
    )

    return dist


def hex2str(num: int, padding: int = 0) -> str:
    """
    Convert hex integer to padded or unpadded string format,
    as used by some proprietary NMEA message types.

    :param int num: hexadecimal integer
    :param padding: no of padded digits (0)
    :return: integer as string
    :rtype: str
    """

    pad = f"{padding:02d}" if padding else ""
    return f"{num:{pad}x}".upper()


def knots2spd(knots: float, unit: str = "MS") -> float:
    """
    Convert speed in knots to speed in specified units.

    :param float knots: knots
    :param unit str: 'MS' (default), 'FS', MPH', 'KMPH'
    :return: speed in m/s, feet/s, mph or kmph
    :rtype: float

    """

    try:
        return knots * KNOTSCONV[unit.upper()]
    except KeyError as err:
        raise KeyError(
            f"Invalid conversion unit {unit.upper()} - must be in {list(KNOTSCONV.keys())}."
        ) from err
    except TypeError as err:
        raise TypeError(
            f"Invalid knots value {knots} - must be float or integer."
        ) from err


def latlon2dmm(lat: float, lon: float) -> tuple[str, str]:
    """
    Converts decimal lat/lon tuple to degrees decimal minutes.

    :param float lat: lat
    :param float lon: lon
    :return: (lat,lon) in d.mm.m format
    :rtype: tuple[str, str]
    """

    latd = deg2dmm(lat, LA)
    lond = deg2dmm(lon, LN)
    return latd, lond


def latlon2dms(lat: float, lon: float) -> tuple[str, str]:
    """
    Converts decimal lat/lon tuple to degrees minutes seconds.

    :param float lat: lat
    :param float lon: lon
    :return: (lat,lon) in d.m.s. format
    :rtype: tuple[str, str]
    """

    latd = deg2dms(lat, LA)
    lond = deg2dms(lon, LN)
    return latd, lond


def leapsecond(dat: datetime, gnss: Literal["G", "E", "C", "J", "I"] = GPS) -> int:
    """
    Get leapsecond offset effective at given GNSS epoch and
    time system. If supplied datetime is timezone naive,
    UTC will be inferred.

    G = GPS, E = Galileo, C = Beidou, J = QZSS, I = IRNSS (NavIC)

    Note: GLONASS is a non-continuous time system which already
    takes into account UTC leapseconds.

    Refer to LEAPSECONDS reference table.

    :param datetime.datetime dat: effective date
    :param Literal["G","E","C","J","I"] gnss: GNSS time system e.g. "G"
    :return: leapsecond offset
    :rtype: int
    """

    def totsec(dt) -> int:
        return (dt - LEAPS0).total_seconds()

    if dat.tzinfo is None:
        dat = dat.replace(tzinfo=timezone.utc)

    ep0 = EPOCH0_BEIDOU if gnss == BDS else EPOCH0_GPS

    if totsec(dat) < LEAPSECONDS[0][0]:
        return 0

    dts = []
    for dt in (dat, ep0):
        dts.append(max((val for key, val in LEAPSECONDS if key <= totsec(dt))))
    return dts[0] - dts[1]


def llh2ecef(
    lat: float,
    lon: float,
    height: float,
    a: float = WGS84_SMAJ_AXIS,
    f: float = WGS84_FLATTENING,
) -> tuple[float, float, float]:
    """
    Convert geodetic coordinates (LLH) to ECEF.

    :param float lat: lat in degrees
    :param float lon: lon on degrees
    :param float height: ellipsoidal height in metres
    :param float a: semi-major axis (6378137.0 for WGS84)
    :param float f: flattening (298.257223563 for WGS84)
    :return: tuple of ECEF (X, Y, Z) as floats
    :rtype: tuple[float, float, float]
    """

    lat, lon = [c * pi / 180 for c in (lat, lon)]

    f = 1 / f
    e2 = f * (2 - f)
    a2 = a**2
    b2 = a2 * (1 - e2)

    N = a / sqrt(1 - e2 * sin(lat) ** 2)
    x = (N + height) * cos(lat) * cos(lon)
    y = (N + height) * cos(lat) * sin(lon)
    z = ((b2 / a2) * N + height) * sin(lat)

    return x, y, z


def llh2iso6709(lat: float, lon: float, alt: float, crs: str = WGS84) -> str:
    """
    Convert decimal degrees and alt to ISO6709 format
    e.g. "+27.5916+086.5640+8850CRSWGS_84/".

    :param float lat: latitude
    :param float lon: longitude
    :param float alt: altitude (hMSL)
    :param float crs: coordinate reference system (default = WGS_84)
    :return: position in ISO6709 format
    :rtype: str

    """

    lati, loni, alti = ["-" if c < 0 else "+" for c in (lat, lon, alt)]
    return f"{lati}{abs(lat)}{loni}{abs(lon)}{alti}{alt}CRS{crs}/"


def msgdesc(msgID: str) -> str:
    """
    Return descriptive string for NMEA msgId.

    :param msgID str: message ID e.g. 'GGA'
    :return: description of message
    :rtype: str

    """
    # pylint: disable=invalid-name

    if msgID in NMEA_MSGIDS:
        return NMEA_MSGIDS[msgID]
    if msgID in NMEA_MSGIDS_PROP:
        return NMEA_MSGIDS_PROP[msgID]
    return f"Unknown msgID {msgID}"


def planar(
    lat1: float,
    lon1: float,
    lat2: float,
    lon2: float,
    radius: float = WGS84_SMAJ_AXIS,
) -> float:
    """
    Calculate planar distance between two coordinates using planar
    approximation formula.

    NB suitable for coordinates less than around 50m apart. For
    larger separations, use the haversine great circle formula.

    :param float lat1: lat1
    :param float lon1: lon1
    :param float lat2: lat2
    :param float lon2: lon2
    :param float radius: radius in m (Earth = 6378137 m)
    :return: planar distance in m
    :rtype: float
    """

    phi1, lambda1, phi2, lambda2 = [c * pi / 180 for c in (lat1, lon1, lat2, lon2)]
    dlambda = (lambda2 - lambda1) * cos(phi1)
    dphi = phi2 - phi1
    dist = radius * sqrt(dlambda * dlambda + dphi * dphi)

    return dist


def time2str(tim: datetime) -> str:
    """
    Convert datetime.time to NMEA formatted string.

    :param datetime.time tim: time
    :return: NMEA formatted time string hhmmss.ss or "" if invalid
    :rtype: str
    """

    try:
        return tim.strftime("%H%M%S.%f")[0:9]
    except (AttributeError, TypeError, ValueError):
        return ""


def time2utc(times: str) -> time | str:
    """
    Convert NMEA Time to UTC datetime.

    :param str times: NMEA time hhmmss.ss
    :return: UTC time hh:mm:ss.ss or "" if invalid
    :rtype: time | str
    """

    try:
        # fast path for well-formed hhmmss[.ss...] - avoids slow strptime
        if (
            len(times) >= 6
            and times[:6].isdigit()
            and (
                len(times) == 6
                or (times[6] == "." and times[7:].isdigit() and len(times) <= 13)
            )
            and times.isascii()
        ):
            frac = times[7:]  # 1-6 digits guaranteed by guard above
            return time(
                int(times[0:2]),
                int(times[2:4]),
                int(times[4:6]),
                int(frac.ljust(6, "0")) if frac else 0,
            )
        if len(times) == 6:  # decimal seconds is omitted
            times = times + ".00"
        utc = datetime.strptime(times, "%H%M%S.%f")
        return utc.time()
    except (TypeError, ValueError):
        return ""


def utc2wnotow(
    utc: datetime | NoneType = None,
    gnss: Literal["G", "E", "C", "J", "I"] = GPS,
    modwno: bool = True,
) -> tuple[int, int, int]:
    """
    Get Week number (wno), Time of Week (tow) in milliseconds
    and leapsecond offset for given GNSS UTC epoch and time system.

    G = GPS, E = Galileo, C = Beidou, J = QZSS, I = IRNSS (NavIC)
    
    Note: GLONASS does not use GPS-style wno or tow.

    If `utc` is None, will default to current UTC datetime.

    :param datetime | NoneType utc: UTC epoch
    :param Literal["G","E","C","J","I"] = GPS) gnss: \
        GNSS time system (GPS)
    :param bool modwno: True = modular wno, False = continuous wno
    :return: wno, tow, leapsecond
    :rtype: tuple[int, int, int]
    """

    if utc is None:
        utc = datetime.now(tz=timezone.utc)
    if utc.tzinfo is None:
        utc = utc.replace(tzinfo=timezone.utc)

    if gnss not in GNSS_WEEKS:
        raise ValueError(f"unsupported GNSS: {gnss!r}")
    ep0, rollover = GNSS_WEEKS[gnss]

    ls = leapsecond(utc, gnss)
    # elapsed time in the GNSS time scale, as integer milliseconds
    ms = (utc - ep0 + timedelta(seconds=ls)) // timedelta(milliseconds=1)
    wno, tow = divmod(ms, WEEK_MS)
    return wno % rollover if modwno else wno, tow, ls


def _to_utc(epoch: datetime, ls: int | NoneType, gnss: str) -> datetime:
    """
    Convert an epoch in GNSS time scale to UTC.
    """

    if ls is None:
        # first estimate UTC, then look up the offset in force at that UTC
        estimate = epoch - timedelta(seconds=leapsecond(epoch, gnss))
        ls = leapsecond(estimate, gnss)
    return epoch - timedelta(seconds=ls)


def wnotow2utc(
    wno: int,
    tow: int,
    ls: int | NoneType = None,
    gnss: Literal["G", "E", "C", "J", "I"] = GPS,
    autoroll: bool = False,
    modwno: bool = True,
) -> datetime:
    """
    Convert week number and seconds of week (expressed as
    milliseconds) for given GNSS epoch to UTC time.

    G = GPS, E = Galileo, C = Beidou, J = QZSS, I = IRNSS (NavIC)

    Note: GLONASS does not use GPS-style wno or tow.

    If `ls` is None (the default), leapsecond offset will be
    automatically derived from NTC reference table.

    If `autoroll` is True (and `modwno` is True), rolls over modular wno to LATEST
    date less than current date.

    e.g. if current date is 2026-04-17:

    wno=366, tow=381600000, gnss=GPS gives...

    - autoroll on:  2026-04-16 09:59:42+00:00
    - autoroll off: 1987-01-15 09:59:56+00:00

    wno=368, tow=610000000, gnss=GPS gives...

    - autoroll on:  2006-09-17 01:26:26+00:00
    - autoroll off: 1987-02-01 01:26:36+00:00

    :param int wno: week number (modular or mon-modular)
    :param int tow: time of week in milliseconds (excess weeks carry into wno)
    :param int | NoneType ls: leapsecond offset (will be derived if None) (None)
    :param Literal["G","E","C","J","I"] = GPS) gnss: GNSS time system (GPS)
    :param bool autoroll: automatic rollover (False)
    :param bool modwno: True = modular wno, False = continuous wno
    :return: GNSS epoch as UTC datetime
    :rtype: datetime
    """

    if gnss not in GNSS_WEEKS:
        raise ValueError(f"unsupported GNSS: {gnss!r}")
    ep0, rollover = GNSS_WEEKS[gnss]

    # carry whole weeks in tow into wno before applying the rollover
    extra, tow = divmod(tow, WEEK_MS)
    wno += extra
    if modwno:
        wno %= rollover

    # epoch in the GNSS time scale
    epoch = ep0 + timedelta(weeks=wno, milliseconds=tow)

    if autoroll and modwno:  # a continuous wno is never rolled
        period = timedelta(weeks=rollover)
        # current = datetime.now(timezone.utc)
        current = datetime.now(timezone.utc) + timedelta(days=1)
        while _to_utc(epoch + period, ls, gnss) <= current:
            epoch += period

    return _to_utc(epoch, ls, gnss)
