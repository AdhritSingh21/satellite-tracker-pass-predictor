"""Propagation smoke tests plus cross-validation against Skyfield.

Skyfield wraps the same SGP4 core but performs the TEME -> ITRS -> geodetic
conversion with its own independent, well-tested machinery, so it acts as an
oracle for our hand-rolled GMST rotation and WGS84 conversion.
"""

import math
from datetime import datetime, timedelta, timezone

import pytest

from sattrack.propagate import (
    GroundPoint,
    ecef_to_geodetic,
    gmst_rad,
    ground_track,
    propagate_teme,
    subpoint,
)

EPOCH = datetime(2019, 12, 9, 16, 38, 29, tzinfo=timezone.utc)  # sample ISS TLE epoch

# Inclination bounds *geocentric* latitude; the *geodetic* latitude we report
# can exceed it by up to ~0.19 deg because of Earth's oblateness.
GEODETIC_LAT_SLACK_DEG = 0.25


def lon_diff_deg(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


class TestPrimitives:
    def test_gmst_at_j2000(self):
        # Known value: GMST at J2000.0 (2000-01-01 12:00 UT) = 280.46062 deg
        g = math.degrees(gmst_rad(datetime(2000, 1, 1, 12, 0, 0, tzinfo=timezone.utc)))
        assert g == pytest.approx(280.46062, abs=1e-3)

    def test_geodetic_roundtrip_on_equator(self):
        # Point on the equator at x-axis, 400 km up
        lat, lon, alt = ecef_to_geodetic((6378.137 + 400.0, 0.0, 0.0))
        assert lat == pytest.approx(0.0, abs=1e-9)
        assert lon == pytest.approx(0.0, abs=1e-9)
        assert alt == pytest.approx(400.0, abs=1e-6)

    def test_geodetic_at_pole(self):
        b = 6378.137 * (1 - 1 / 298.257223563)
        lat, _, alt = ecef_to_geodetic((0.0, 0.0, b + 100.0))
        assert lat == pytest.approx(90.0)
        assert alt == pytest.approx(100.0, abs=1e-6)


class TestSmoke:
    def test_iss_state_at_epoch(self, iss):
        r, v = propagate_teme(iss, EPOCH)
        radius = math.sqrt(sum(c * c for c in r))
        speed = math.sqrt(sum(c * c for c in v))
        # LEO: geocentric radius ~6790 km, orbital speed ~7.66 km/s
        assert 6650.0 < radius < 6850.0
        assert 7.4 < speed < 7.9

    def test_subpoint_altitude_and_latitude_bounds(self, iss):
        pt = subpoint(iss, EPOCH)
        assert isinstance(pt, GroundPoint)
        assert 300.0 < pt.altitude_km < 500.0
        assert abs(pt.latitude_deg) <= iss.inclination_deg + GEODETIC_LAT_SLACK_DEG
        assert -180.0 <= pt.longitude_deg <= 180.0

    def test_ground_track_shape(self, iss):
        points = ground_track(iss, EPOCH, duration_minutes=90.0, step_seconds=60.0)
        assert len(points) == 91  # inclusive of both ends
        assert all(b.time - a.time == timedelta(seconds=60) for a, b in zip(points, points[1:]))
        # latitude must stay inside the (geodetic-widened) inclination band
        assert all(abs(p.latitude_deg) <= iss.inclination_deg + GEODETIC_LAT_SLACK_DEG for p in points)
        # one ~93-min orbit crosses the equator twice
        signs = [p.latitude_deg >= 0 for p in points]
        assert sum(1 for a, b in zip(signs, signs[1:]) if a != b) == 2


@pytest.fixture(scope="module")
def skyfield_iss(iss):
    from skyfield.api import EarthSatellite, load

    ts = load.timescale()
    return ts, EarthSatellite(iss.line1, iss.line2, iss.name, ts)


class TestSkyfieldCrossValidation:
    """Compare our TEME->ECEF->WGS84 chain against Skyfield's."""

    @pytest.mark.parametrize("offset_minutes", [0.0, 13.7, 45.0, 92.9, 720.0])
    def test_subpoint_matches_skyfield(self, iss, skyfield_iss, offset_minutes):
        from skyfield.api import wgs84

        ts, sf_sat = skyfield_iss
        when = EPOCH + timedelta(minutes=offset_minutes)

        ours = subpoint(iss, when)
        sp = wgs84.subpoint(sf_sat.at(ts.from_datetime(when)))

        assert abs(ours.latitude_deg - sp.latitude.degrees) < 0.02
        assert lon_diff_deg(ours.longitude_deg, sp.longitude.degrees) < 0.05
        assert abs(ours.altitude_km - sp.elevation.km) < 1.0
