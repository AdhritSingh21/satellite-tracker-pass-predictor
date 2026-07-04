"""FastAPI backend exposing the sattrack library over HTTP.

No orbital math lives here: endpoints validate inputs, call into
sattrack.tle / sattrack.propagate / sattrack.passes, and shape flat JSON
(at most one level of nesting; field names mirror the library dataclasses,
forming a stable contract for the dashboard).

Run:  python -m uvicorn sattrack.api:app --reload
Docs: http://127.0.0.1:8000/docs
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated

import requests
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from sattrack import __version__
from sattrack.passes import GroundStation, predict_passes
from sattrack.propagate import PropagationError, ground_track, parse_utc
from sattrack.tle import (
    SatelliteLookupError,
    TLE,
    TLEError,
    fetch_group,
    load_tles,
    select_satellite,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
DEFAULT_GROUP = "stations"
STALE_TLE_DAYS = 7.0
MAX_TRACK_POINTS = 10_001
_GROUP_RE = re.compile(r"^[A-Za-z0-9_-]+$")

app = FastAPI(
    title="sattrack API",
    version=__version__,
    description="TLE ingestion, SGP4 ground tracks, and ground-station pass prediction.",
)

# Localhost dev origins only: this exists solely so the future Vite dashboard
# (Milestone 4) can call the API during development. Widen deliberately, never
# by default.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------- responses

class HealthResponse(BaseModel):
    status: str
    service: str
    version: str
    time_utc: datetime


class SatelliteInfo(BaseModel):
    name: str
    norad_id: int
    intl_designator: str
    epoch: datetime
    inclination_deg: float
    raan_deg: float
    eccentricity: float
    arg_perigee_deg: float
    mean_anomaly_deg: float
    mean_motion_rev_per_day: float
    period_minutes: float
    age_days: float


class SatelliteBrief(BaseModel):
    name: str
    norad_id: int
    epoch: datetime


class SatellitesResponse(BaseModel):
    source: str
    count: int
    satellites: list[SatelliteInfo]


class TrackPoint(BaseModel):
    time: datetime
    latitude_deg: float
    longitude_deg: float
    altitude_km: float


class TrackResponse(BaseModel):
    satellite: SatelliteBrief
    start: datetime
    minutes: float
    step_seconds: float
    tle_age_days: float
    stale_tle: bool
    points: list[TrackPoint]


class StationInfo(BaseModel):
    latitude_deg: float
    longitude_deg: float
    altitude_m: float


class PassInfo(BaseModel):
    aos: datetime
    aos_azimuth_deg: float
    tca: datetime
    max_elevation_deg: float
    los: datetime
    los_azimuth_deg: float
    duration_s: float
    duration: str


class PassesResponse(BaseModel):
    satellite: SatelliteBrief
    station: StationInfo
    start: datetime
    hours: float
    min_elevation_deg: float
    tle_age_days: float
    stale_tle: bool
    count: int
    passes: list[PassInfo]


# ------------------------------------------------------------------ helpers

def _tle_source(
    tle_file: Annotated[str | None, Query(description="TLE file path inside the project data/ directory")] = None,
    group: Annotated[str | None, Query(description="CelesTrak group name (cached fetch)")] = None,
) -> tuple[str, list[TLE]]:
    """Resolve the TLE source for an endpoint: local file XOR CelesTrak group."""
    if tle_file and group:
        raise HTTPException(400, "pass either tle_file or group, not both")

    if tle_file:
        path = Path(tle_file)
        path = (path if path.is_absolute() else REPO_ROOT / path).resolve()
        if not path.is_relative_to(DATA_DIR):
            raise HTTPException(400, "tle_file must be inside the project data/ directory")
        if not path.is_file():
            raise HTTPException(404, f"TLE file not found: {path.relative_to(REPO_ROOT).as_posix()}")
    else:
        group = group or DEFAULT_GROUP
        if not _GROUP_RE.match(group):
            raise HTTPException(400, f"invalid group name {group!r}")
        try:
            path = fetch_group(group)
        except requests.RequestException as exc:
            raise HTTPException(503, f"CelesTrak unreachable and no fresh cache for group {group!r}: {exc}")

    try:
        sats = load_tles(path)
    except TLEError as exc:
        raise HTTPException(400, f"malformed TLE data in {path.name}: {exc}")
    return path.relative_to(REPO_ROOT).as_posix(), sats


TLESource = Annotated[tuple[str, list[TLE]], Depends(_tle_source)]


def _select(sats: list[TLE], name: str | None, norad_id: int | None) -> TLE:
    try:
        return select_satellite(sats, name=name, norad_id=norad_id)
    except SatelliteLookupError as exc:
        available = ", ".join(f"{s.norad_id} ({s.name})" for s in exc.candidates)
        status = 404 if exc.kind == "not_found" else 400
        raise HTTPException(status, f"{exc}; available: {available}")


def _parse_start(value: str | None) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    try:
        return parse_utc(value)
    except ValueError as exc:
        raise HTTPException(400, f"invalid start time {value!r}: {exc}")


def _brief(sat: TLE) -> SatelliteBrief:
    return SatelliteBrief(name=sat.name, norad_id=sat.norad_id, epoch=sat.epoch)


# ---------------------------------------------------------------- endpoints

@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", service="sattrack", version=__version__,
                          time_utc=datetime.now(timezone.utc))


@app.get("/satellites", response_model=SatellitesResponse)
def satellites(source: TLESource) -> SatellitesResponse:
    src, sats = source
    infos = [
        SatelliteInfo(
            name=s.name, norad_id=s.norad_id, intl_designator=s.intl_designator,
            epoch=s.epoch, inclination_deg=s.inclination_deg, raan_deg=s.raan_deg,
            eccentricity=s.eccentricity, arg_perigee_deg=s.arg_perigee_deg,
            mean_anomaly_deg=s.mean_anomaly_deg,
            mean_motion_rev_per_day=s.mean_motion_rev_per_day,
            period_minutes=s.period_minutes, age_days=round(s.age_days(), 3),
        )
        for s in sats
    ]
    return SatellitesResponse(source=src, count=len(infos), satellites=infos)


@app.get("/track/{norad_id}", response_model=TrackResponse)
def track(
    norad_id: int,
    source: TLESource,
    start: Annotated[str | None, Query(description="UTC ISO-8601 start time (default: now)")] = None,
    minutes: Annotated[float, Query(gt=0.0, le=10080.0, description="track length")] = 90.0,
    step_seconds: Annotated[float, Query(ge=1.0, le=3600.0)] = 60.0,
) -> TrackResponse:
    _, sats = source
    sat = _select(sats, None, norad_id)
    begin = _parse_start(start)

    n_points = int(round(minutes * 60.0 / step_seconds)) + 1
    if n_points > MAX_TRACK_POINTS:
        raise HTTPException(
            422, f"minutes/step_seconds would produce {n_points} points (max {MAX_TRACK_POINTS})")

    try:
        points = ground_track(sat, begin, duration_minutes=minutes, step_seconds=step_seconds)
    except PropagationError as exc:
        raise HTTPException(422, f"propagation failed: {exc}")

    age = sat.age_days(begin)
    return TrackResponse(
        satellite=_brief(sat), start=begin, minutes=minutes, step_seconds=step_seconds,
        tle_age_days=round(age, 3), stale_tle=abs(age) > STALE_TLE_DAYS,
        points=[TrackPoint(time=p.time, latitude_deg=p.latitude_deg,
                           longitude_deg=p.longitude_deg, altitude_km=p.altitude_km)
                for p in points],
    )


@app.get("/passes", response_model=PassesResponse)
def passes(
    source: TLESource,
    lat: Annotated[float, Query(ge=-90.0, le=90.0, description="station geodetic latitude, deg N")],
    lon: Annotated[float, Query(ge=-180.0, le=180.0, description="station longitude, deg E")],
    alt_m: Annotated[float, Query(ge=-500.0, le=10000.0, description="station altitude, metres")] = 0.0,
    norad_id: Annotated[int | None, Query(description="NORAD catalog number")] = None,
    sat: Annotated[str | None, Query(description="satellite name substring (case-insensitive)")] = None,
    start: Annotated[str | None, Query(description="UTC ISO-8601 start time (default: now)")] = None,
    hours: Annotated[float, Query(gt=0.0, le=168.0)] = 24.0,
    min_elevation_deg: Annotated[float, Query(ge=0.0, le=90.0)] = 10.0,
    step_seconds: Annotated[float, Query(ge=1.0, le=120.0)] = 30.0,
) -> PassesResponse:
    _, sats = source
    if norad_id is None and sat is None:
        raise HTTPException(400, "provide a satellite selector: norad_id or sat")
    tle = _select(sats, sat, norad_id)
    begin = _parse_start(start)
    station = GroundStation(latitude_deg=lat, longitude_deg=lon, altitude_m=alt_m)

    try:
        found = predict_passes(tle, station, begin, hours=hours,
                               min_elevation_deg=min_elevation_deg, step_seconds=step_seconds)
    except PropagationError as exc:
        raise HTTPException(422, f"propagation failed: {exc}")

    age = tle.age_days(begin)
    return PassesResponse(
        satellite=_brief(tle),
        station=StationInfo(latitude_deg=lat, longitude_deg=lon, altitude_m=alt_m),
        start=begin, hours=hours, min_elevation_deg=min_elevation_deg,
        tle_age_days=round(age, 3), stale_tle=abs(age) > STALE_TLE_DAYS,
        count=len(found),
        passes=[PassInfo(aos=p.aos, aos_azimuth_deg=p.aos_azimuth_deg,
                         tca=p.tca, max_elevation_deg=p.max_elevation_deg,
                         los=p.los, los_azimuth_deg=p.los_azimuth_deg,
                         duration_s=p.duration_s, duration=p.duration)
                for p in found],
    )
