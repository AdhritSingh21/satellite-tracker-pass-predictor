"""Ground-station pass prediction: topocentric look angles and AOS/TCA/LOS search.

Geometry: the satellite's ECEF position (from sattrack.propagate) minus the
station's ECEF position gives the slant-range vector, which is rotated into
the station's local SEZ (South-East-Zenith) frame using the *geodetic*
latitude/longitude (Vallado, "Fundamentals of Astrodynamics and Applications",
4th ed., section 4.4). Elevation and azimuth follow directly.

Approximations (consistent with the README): atmospheric refraction is
neglected (~0.5 deg near the horizon, i.e. seconds of timing at pass edges);
UT1~=UTC and polar-motion caveats are inherited from sattrack.propagate.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

from sgp4.api import Satrec

from sattrack.propagate import _to_utc, geodetic_to_ecef, sgp4_at, teme_to_ecef
from sattrack.tle import TLE

DEFAULT_MIN_ELEVATION_DEG = 10.0
DEFAULT_STEP_SECONDS = 30.0
CROSSING_TOL_SECONDS = 0.1
_INVPHI = (math.sqrt(5.0) - 1.0) / 2.0


@dataclass(frozen=True)
class GroundStation:
    """Observer site defined by geodetic WGS84 coordinates."""

    latitude_deg: float
    longitude_deg: float
    altitude_m: float = 0.0
    name: str = "ground station"

    def __post_init__(self) -> None:
        if not -90.0 <= self.latitude_deg <= 90.0:
            raise ValueError(f"latitude {self.latitude_deg} outside [-90, 90]")
        if not -180.0 <= self.longitude_deg <= 180.0:
            raise ValueError(f"longitude {self.longitude_deg} outside [-180, 180]")
        lat = math.radians(self.latitude_deg)
        lon = math.radians(self.longitude_deg)
        object.__setattr__(self, "_sin_lat", math.sin(lat))
        object.__setattr__(self, "_cos_lat", math.cos(lat))
        object.__setattr__(self, "_sin_lon", math.sin(lon))
        object.__setattr__(self, "_cos_lon", math.cos(lon))
        object.__setattr__(
            self, "_ecef_km",
            geodetic_to_ecef(self.latitude_deg, self.longitude_deg, self.altitude_m / 1000.0),
        )

    @property
    def ecef_km(self) -> tuple[float, float, float]:
        return self._ecef_km


@dataclass(frozen=True)
class LookAngles:
    azimuth_deg: float
    elevation_deg: float
    range_km: float


@dataclass(frozen=True)
class Pass:
    """One pass above the elevation mask. AOS/LOS are mask crossings, except
    when the pass is already in progress at the search-window start (AOS is
    then the window start) or still in progress at the window end (LOS is the
    window end)."""

    aos: datetime
    aos_azimuth_deg: float
    tca: datetime
    max_elevation_deg: float
    los: datetime
    los_azimuth_deg: float

    @property
    def duration_s(self) -> float:
        return (self.los - self.aos).total_seconds()

    @property
    def duration(self) -> str:
        """mm:ss."""
        total = int(round(self.duration_s))
        return f"{total // 60:02d}:{total % 60:02d}"


def ecef_to_azel(r_sat_ecef_km: tuple[float, float, float], station: GroundStation) -> LookAngles:
    """Look angles from `station` to an ECEF satellite position (SEZ rotation)."""
    sx, sy, sz = station.ecef_km
    dx, dy, dz = r_sat_ecef_km[0] - sx, r_sat_ecef_km[1] - sy, r_sat_ecef_km[2] - sz
    sin_lat, cos_lat = station._sin_lat, station._cos_lat
    sin_lon, cos_lon = station._sin_lon, station._cos_lon

    rho_s = sin_lat * cos_lon * dx + sin_lat * sin_lon * dy - cos_lat * dz
    rho_e = -sin_lon * dx + cos_lon * dy
    rho_z = cos_lat * cos_lon * dx + cos_lat * sin_lon * dy + sin_lat * dz

    rng = math.sqrt(rho_s * rho_s + rho_e * rho_e + rho_z * rho_z)
    elevation = math.degrees(math.asin(rho_z / rng))
    azimuth = math.degrees(math.atan2(rho_e, -rho_s)) % 360.0
    return LookAngles(azimuth_deg=azimuth, elevation_deg=elevation, range_km=rng)


def look_angles(tle: TLE, station: GroundStation, when: datetime) -> LookAngles:
    """Look angles from `station` to `tle`'s satellite at `when`."""
    when = _to_utc(when)
    sat = Satrec.twoline2rv(tle.line1, tle.line2)
    r_teme, _ = sgp4_at(sat, when)
    return ecef_to_azel(teme_to_ecef(r_teme, when), station)


def predict_passes(
    tle: TLE,
    station: GroundStation,
    start: datetime,
    hours: float = 24.0,
    min_elevation_deg: float = DEFAULT_MIN_ELEVATION_DEG,
    step_seconds: float = DEFAULT_STEP_SECONDS,
) -> list[Pass]:
    """Find passes above `min_elevation_deg` between `start` and `start + hours`.

    Coarse elevation scan every `step_seconds` (a LEO pass above the mask lasts
    minutes, so the default 30 s cannot skip one), then each mask crossing is
    refined by bisection and the culmination by golden-section search.
    """
    start = _to_utc(start)
    end = start + timedelta(hours=hours)
    sat = Satrec.twoline2rv(tle.line1, tle.line2)

    def angles(when: datetime) -> LookAngles:
        r_teme, _ = sgp4_at(sat, when)
        return ecef_to_azel(teme_to_ecef(r_teme, when), station)

    def elev_minus_mask(when: datetime) -> float:
        return angles(when).elevation_deg - min_elevation_deg

    n_steps = int(math.ceil(hours * 3600.0 / step_seconds))
    times = [start + timedelta(seconds=i * step_seconds) for i in range(n_steps + 1)]
    if times[-1] > end:
        times[-1] = end
    elevations = [angles(t).elevation_deg for t in times]

    passes: list[Pass] = []
    rise: datetime | None = times[0] if elevations[0] > min_elevation_deg else None
    rise_idx = 0

    for i in range(1, len(times)):
        was_up = elevations[i - 1] > min_elevation_deg
        is_up = elevations[i] > min_elevation_deg
        if not was_up and is_up:
            rise = _bisect_crossing(elev_minus_mask, times[i - 1], times[i])
            rise_idx = i
        elif was_up and not is_up and rise is not None:
            los = _bisect_crossing(elev_minus_mask, times[i - 1], times[i])
            passes.append(_build_pass(angles, times, elevations, rise, rise_idx, i - 1, los, step_seconds))
            rise = None

    if rise is not None:  # still above the mask at the window end
        passes.append(_build_pass(angles, times, elevations, rise, rise_idx, len(times) - 1, times[-1], step_seconds))
    return passes


def _build_pass(angles, times, elevations, aos, first_up_idx, last_up_idx, los, step_seconds) -> Pass:
    seed_idx = max(range(first_up_idx, last_up_idx + 1), key=lambda i: elevations[i])
    step = timedelta(seconds=step_seconds)
    lo = max(aos, times[seed_idx] - step)
    hi = min(los, times[seed_idx] + step)
    tca = _golden_max(lambda t: angles(t).elevation_deg, lo, hi)
    return Pass(
        aos=aos,
        aos_azimuth_deg=angles(aos).azimuth_deg,
        tca=tca,
        max_elevation_deg=angles(tca).elevation_deg,
        los=los,
        los_azimuth_deg=angles(los).azimuth_deg,
    )


def _bisect_crossing(f, t_lo: datetime, t_hi: datetime, tol_s: float = CROSSING_TOL_SECONDS) -> datetime:
    """Zero of f (which changes sign on [t_lo, t_hi]) to within tol_s seconds."""
    f_lo = f(t_lo)
    while (t_hi - t_lo).total_seconds() > tol_s:
        mid = t_lo + (t_hi - t_lo) / 2
        f_mid = f(mid)
        if (f_mid < 0.0) == (f_lo < 0.0):
            t_lo, f_lo = mid, f_mid
        else:
            t_hi = mid
    return t_lo + (t_hi - t_lo) / 2


def _golden_max(f, t_lo: datetime, t_hi: datetime, tol_s: float = CROSSING_TOL_SECONDS) -> datetime:
    """Maximum of unimodal f on [t_lo, t_hi] to within tol_s seconds."""
    span = (t_hi - t_lo).total_seconds()
    a, b = 0.0, span
    c = b - _INVPHI * (b - a)
    d = a + _INVPHI * (b - a)
    fc = f(t_lo + timedelta(seconds=c))
    fd = f(t_lo + timedelta(seconds=d))
    while b - a > tol_s:
        if fc > fd:
            b, d, fd = d, c, fc
            c = b - _INVPHI * (b - a)
            fc = f(t_lo + timedelta(seconds=c))
        else:
            a, c, fc = c, d, fd
            d = a + _INVPHI * (b - a)
            fd = f(t_lo + timedelta(seconds=d))
    return t_lo + timedelta(seconds=(a + b) / 2.0)
