"""SGP4 propagation and TEME -> ECEF -> WGS84 geodetic conversion.

Frame chain and approximations (see README for accuracy discussion):

1. SGP4 (via the `sgp4` library) outputs position/velocity in the TEME frame.
2. TEME -> ECEF (pseudo Earth-fixed) by rotating about the pole through GMST,
   using the IAU-1982 GMST polynomial (Vallado, "Fundamentals of Astrodynamics
   and Applications", 4th ed., algorithm 15). UT1 is approximated by UTC
   (|UT1-UTC| < 0.9 s, worth < ~0.5 km of ground-track longitude). Polar
   motion (metres) is neglected.
3. ECEF -> geodetic latitude/longitude/altitude on the WGS84 ellipsoid by
   fixed-point iteration on the geodetic latitude.

The whole chain is cross-validated against Skyfield in tests/test_propagate.py.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable

from sgp4.api import SGP4_ERRORS, Satrec, jday

from sattrack.tle import TLE

WGS84_A_KM = 6378.137
WGS84_F = 1.0 / 298.257223563
WGS84_E2 = WGS84_F * (2.0 - WGS84_F)  # first eccentricity squared


class PropagationError(RuntimeError):
    """SGP4 reported a non-zero error code (e.g. decayed satellite)."""


@dataclass(frozen=True)
class GroundPoint:
    """Sub-satellite point at one instant."""

    time: datetime
    latitude_deg: float
    longitude_deg: float
    altitude_km: float


def _to_utc(when: datetime) -> datetime:
    if when.tzinfo is None:
        return when.replace(tzinfo=timezone.utc)
    return when.astimezone(timezone.utc)


def parse_utc(value: str) -> datetime:
    """ISO-8601 string -> aware UTC datetime; naive input is treated as UTC.

    Raises ValueError on unparseable input.
    """
    return _to_utc(datetime.fromisoformat(value))


def _jday(when: datetime) -> tuple[float, float]:
    when = _to_utc(when)
    return jday(
        when.year, when.month, when.day,
        when.hour, when.minute, when.second + when.microsecond * 1e-6,
    )


def gmst_rad(when: datetime) -> float:
    """Greenwich Mean Sidereal Time (IAU-1982) in radians, UT1 ~= UTC."""
    jd, fr = _jday(when)
    t = (jd + fr - 2451545.0) / 36525.0
    gmst_sec = (
        67310.54841
        + (876600.0 * 3600.0 + 8640184.812866) * t
        + 0.093104 * t * t
        - 6.2e-6 * t * t * t
    )
    return (gmst_sec % 86400.0) * (2.0 * math.pi / 86400.0)


def teme_to_ecef(r_teme_km: tuple[float, float, float], when: datetime) -> tuple[float, float, float]:
    """Rotate a TEME position vector into ECEF through GMST."""
    g = gmst_rad(when)
    x, y, z = r_teme_km
    cos_g, sin_g = math.cos(g), math.sin(g)
    return (cos_g * x + sin_g * y, -sin_g * x + cos_g * y, z)


def ecef_to_geodetic(r_ecef_km: tuple[float, float, float]) -> tuple[float, float, float]:
    """ECEF position -> (geodetic latitude deg, longitude deg, altitude km) on WGS84."""
    x, y, z = r_ecef_km
    lon = math.atan2(y, x)
    p = math.hypot(x, y)

    if p < 1e-9:  # on the polar axis; longitude is arbitrary
        b = WGS84_A_KM * (1.0 - WGS84_F)
        return (math.copysign(90.0, z), 0.0, abs(z) - b)

    lat = math.atan2(z, p * (1.0 - WGS84_E2))  # spherical-ish first guess
    for _ in range(10):
        sin_lat, cos_lat = math.sin(lat), math.cos(lat)
        w = math.sqrt(1.0 - WGS84_E2 * sin_lat * sin_lat)
        # altitude via p*cos + z*sin stays well-conditioned near the poles,
        # unlike the p/cos(lat) - N form
        alt = p * cos_lat + z * sin_lat - WGS84_A_KM * w
        n = WGS84_A_KM / w
        new_lat = math.atan2(z, p * (1.0 - WGS84_E2 * n / (n + alt)))
        if abs(new_lat - lat) < 1e-12:
            lat = new_lat
            break
        lat = new_lat

    sin_lat, cos_lat = math.sin(lat), math.cos(lat)
    w = math.sqrt(1.0 - WGS84_E2 * sin_lat * sin_lat)
    alt = p * cos_lat + z * sin_lat - WGS84_A_KM * w
    return (math.degrees(lat), math.degrees(lon), alt)


def geodetic_to_ecef(lat_deg: float, lon_deg: float, alt_km: float = 0.0) -> tuple[float, float, float]:
    """Geodetic WGS84 coordinates -> ECEF position in km (inverse of ecef_to_geodetic)."""
    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    sin_lat, cos_lat = math.sin(lat), math.cos(lat)
    n = WGS84_A_KM / math.sqrt(1.0 - WGS84_E2 * sin_lat * sin_lat)
    return (
        (n + alt_km) * cos_lat * math.cos(lon),
        (n + alt_km) * cos_lat * math.sin(lon),
        (n * (1.0 - WGS84_E2) + alt_km) * sin_lat,
    )


def sgp4_at(sat: Satrec, when: datetime):
    """TEME position/velocity from an initialized Satrec at `when` (UTC)."""
    jd, fr = _jday(when)
    err, r, v = sat.sgp4(jd, fr)
    if err != 0:
        raise PropagationError(f"SGP4 error {err}: {SGP4_ERRORS[err]}")
    return r, v


_sgp4_at = sgp4_at  # backwards-compatible alias


def propagate_teme(tle: TLE, when: datetime) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """Position (km) and velocity (km/s) in TEME at `when`."""
    sat = Satrec.twoline2rv(tle.line1, tle.line2)
    return sgp4_at(sat, when)


def subpoint(tle: TLE, when: datetime) -> GroundPoint:
    """Sub-satellite geodetic point at `when`."""
    when = _to_utc(when)
    r_teme, _ = propagate_teme(tle, when)
    lat, lon, alt = ecef_to_geodetic(teme_to_ecef(r_teme, when))
    return GroundPoint(time=when, latitude_deg=lat, longitude_deg=_wrap_lon(lon), altitude_km=alt)


def _wrap_lon(lon_deg: float) -> float:
    return (lon_deg + 180.0) % 360.0 - 180.0


def ground_track(
    tle: TLE,
    start: datetime,
    duration_minutes: float = 90.0,
    step_seconds: float = 60.0,
) -> list[GroundPoint]:
    """Sub-satellite points from `start` to `start + duration`, inclusive of both ends."""
    start = _to_utc(start)
    sat = Satrec.twoline2rv(tle.line1, tle.line2)
    n_steps = int(round(duration_minutes * 60.0 / step_seconds))
    points: list[GroundPoint] = []
    for i in range(n_steps + 1):
        when = start + timedelta(seconds=i * step_seconds)
        r_teme, _ = sgp4_at(sat, when)
        lat, lon, alt = ecef_to_geodetic(teme_to_ecef(r_teme, when))
        points.append(GroundPoint(time=when, latitude_deg=lat, longitude_deg=_wrap_lon(lon), altitude_km=alt))
    return points
