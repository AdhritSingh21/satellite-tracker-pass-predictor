"""sattrack: TLE ingestion, SGP4 propagation, and ground-track generation."""

from sattrack.tle import (
    SatelliteLookupError,
    TLE,
    TLEError,
    fetch_group,
    load_tles,
    parse_tle,
    select_satellite,
    tle_checksum,
)
from sattrack.propagate import (
    GroundPoint,
    PropagationError,
    ground_track,
    parse_utc,
    propagate_teme,
    subpoint,
)
from sattrack.passes import GroundStation, LookAngles, Pass, look_angles, predict_passes

__version__ = "0.3.0"

__all__ = [
    "TLE",
    "TLEError",
    "SatelliteLookupError",
    "fetch_group",
    "load_tles",
    "parse_tle",
    "parse_utc",
    "select_satellite",
    "tle_checksum",
    "GroundPoint",
    "PropagationError",
    "ground_track",
    "propagate_teme",
    "subpoint",
    "GroundStation",
    "LookAngles",
    "Pass",
    "look_angles",
    "predict_passes",
    "__version__",
]
