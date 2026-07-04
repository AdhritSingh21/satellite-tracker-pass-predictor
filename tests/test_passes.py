"""Pass-prediction tests: SEZ geometry, AOS/TCA/LOS search, Skyfield oracle, CLI.

Offline-only: everything runs against the bundled 2019 ISS sample TLE or pure
synthetic ECEF vectors. Skyfield uses its builtin timescale (no download).
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from sattrack.passes import GroundStation, ecef_to_azel, look_angles, predict_passes
from sattrack.propagate import ecef_to_geodetic, geodetic_to_ecef

SAMPLE_TLE_PATH = Path(__file__).resolve().parent.parent / "data" / "sample_tles.txt"
START = datetime(2019, 12, 9, 16, 38, 29, tzinfo=timezone.utc)  # sample ISS TLE epoch
HOURS = 24.0
MASK_DEG = 10.0
STATION = GroundStation(latitude_deg=40.0, longitude_deg=-83.0)  # Columbus, OH


def lon_wrap(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


class TestGeometry:
    @pytest.mark.parametrize("lat,lon", [(0.0, 0.0), (40.0, -83.0), (-75.0, 170.0)])
    def test_zenith_target_is_ninety_degrees(self, lat, lon):
        # Same geodetic lat/lon at 400 km altitude lies on the station's local
        # vertical by construction, so elevation must be exactly 90 deg.
        station = GroundStation(latitude_deg=lat, longitude_deg=lon)
        overhead = geodetic_to_ecef(lat, lon, 400.0)
        la = ecef_to_azel(overhead, station)
        assert la.elevation_deg == pytest.approx(90.0, abs=1e-6)
        assert la.range_km == pytest.approx(400.0, abs=0.5)

    def test_azimuth_cardinal_directions_from_equator(self):
        station = GroundStation(latitude_deg=0.0, longitude_deg=0.0)
        north = ecef_to_azel(geodetic_to_ecef(5.0, 0.0, 400.0), station)
        east = ecef_to_azel(geodetic_to_ecef(0.0, 5.0, 400.0), station)
        south = ecef_to_azel(geodetic_to_ecef(-5.0, 0.0, 400.0), station)
        west = ecef_to_azel(geodetic_to_ecef(0.0, -5.0, 400.0), station)
        assert north.azimuth_deg == pytest.approx(0.0, abs=1e-6) or north.azimuth_deg == pytest.approx(360.0, abs=1e-6)
        assert east.azimuth_deg == pytest.approx(90.0, abs=1e-6)
        assert south.azimuth_deg == pytest.approx(180.0, abs=1e-6)
        assert west.azimuth_deg == pytest.approx(270.0, abs=1e-6)
        assert all(0.0 < la.elevation_deg < 90.0 for la in (north, east, south, west))

    def test_surface_point_far_away_is_below_horizon(self):
        station = GroundStation(latitude_deg=0.0, longitude_deg=0.0)
        far = ecef_to_azel(geodetic_to_ecef(0.0, 30.0, 0.0), station)
        assert far.elevation_deg < 0.0

    @pytest.mark.parametrize("lat,lon,alt_km", [
        (0.0, 0.0, 0.0), (40.0, -83.0, 0.2), (89.9, 10.0, 1.0), (-51.6, 179.5, 420.0),
    ])
    def test_geodetic_ecef_roundtrip(self, lat, lon, alt_km):
        back_lat, back_lon, back_alt = ecef_to_geodetic(geodetic_to_ecef(lat, lon, alt_km))
        assert back_lat == pytest.approx(lat, abs=1e-9)
        assert lon_wrap(back_lon, lon) < 1e-9
        assert back_alt == pytest.approx(alt_km, abs=1e-9)

    def test_station_validation(self):
        with pytest.raises(ValueError, match="latitude"):
            GroundStation(latitude_deg=91.0, longitude_deg=0.0)
        with pytest.raises(ValueError, match="longitude"):
            GroundStation(latitude_deg=0.0, longitude_deg=181.0)


@pytest.fixture(scope="module")
def iss_passes(iss):
    return predict_passes(iss, STATION, START, hours=HOURS, min_elevation_deg=MASK_DEG)


@pytest.fixture(scope="module")
def complete_passes(iss_passes):
    """Passes not truncated by the search-window edges."""
    end = START + timedelta(hours=HOURS)
    return [p for p in iss_passes if p.aos > START and p.los < end]


class TestPassDetection:
    def test_plausible_pass_count(self, iss_passes):
        # 51.6 deg-inclination LEO over a 40 N site, 10 deg mask, 24 h
        assert 1 <= len(iss_passes) <= 8

    def test_pass_structure(self, iss_passes):
        for p in iss_passes:
            assert p.aos < p.tca < p.los
            assert 60.0 <= p.duration_s <= 900.0
            assert p.max_elevation_deg >= MASK_DEG
            assert 0.0 <= p.aos_azimuth_deg < 360.0
            assert 0.0 <= p.los_azimuth_deg < 360.0
        for a, b in zip(iss_passes, iss_passes[1:]):
            assert a.los < b.aos

    def test_crossings_refined_to_mask(self, iss, complete_passes):
        assert complete_passes  # sanity: the window contains full passes
        for p in complete_passes:
            assert look_angles(iss, STATION, p.aos).elevation_deg == pytest.approx(MASK_DEG, abs=0.05)
            assert look_angles(iss, STATION, p.los).elevation_deg == pytest.approx(MASK_DEG, abs=0.05)

    def test_culmination_is_local_max(self, iss, complete_passes):
        for p in complete_passes:
            for offset in (-20.0, 20.0):
                nearby = look_angles(iss, STATION, p.tca + timedelta(seconds=offset))
                assert nearby.elevation_deg <= p.max_elevation_deg + 1e-6


@pytest.fixture(scope="module")
def skyfield_setup(iss):
    from skyfield.api import EarthSatellite, load, wgs84

    ts = load.timescale()
    sf_sat = EarthSatellite(iss.line1, iss.line2, iss.name, ts)
    topos = wgs84.latlon(STATION.latitude_deg, STATION.longitude_deg,
                         elevation_m=STATION.altitude_m)
    return ts, sf_sat, topos


@pytest.fixture(scope="module")
def skyfield_triples(skyfield_setup):
    """Complete (rise, culminate, set) triples from Skyfield's find_events."""
    ts, sf_sat, topos = skyfield_setup
    t0 = ts.from_datetime(START)
    t1 = ts.from_datetime(START + timedelta(hours=HOURS))
    times, events = sf_sat.find_events(topos, t0, t1, altitude_degrees=MASK_DEG)
    triples, i = [], 0
    while i + 2 < len(events):
        if events[i] == 0 and events[i + 1] == 1 and events[i + 2] == 2:
            triples.append(tuple(times[i + k].utc_datetime() for k in range(3)))
            i += 3
        else:
            i += 1
    return triples


class TestSkyfieldOracle:
    def test_same_pass_count(self, complete_passes, skyfield_triples):
        assert len(complete_passes) == len(skyfield_triples)

    def test_event_times_and_max_elevation(self, complete_passes, skyfield_setup, skyfield_triples):
        ts, sf_sat, topos = skyfield_setup
        for ours, (sf_rise, sf_culm, sf_set) in zip(complete_passes, skyfield_triples):
            assert abs((ours.aos - sf_rise).total_seconds()) < 5.0
            assert abs((ours.tca - sf_culm).total_seconds()) < 10.0
            assert abs((ours.los - sf_set).total_seconds()) < 5.0

            alt, _, _ = (sf_sat - topos).at(ts.from_datetime(sf_culm)).altaz()
            assert ours.max_elevation_deg == pytest.approx(alt.degrees, abs=0.3)


class TestCLI:
    ARGS = ["passes", "--tle", str(SAMPLE_TLE_PATH), "--sat", "ISS",
            "--lat", "40.0", "--lon", "-83.0", "--start", "2019-12-09T16:38:29"]

    def test_passes_smoke(self, capsys, iss_passes):
        from sattrack.cli import main

        rc = main(self.ARGS + ["--hours", "24"])
        out = capsys.readouterr().out
        assert rc == 0
        assert "AOS" in out and "MAX EL" in out
        rows = [ln for ln in out.splitlines() if ln.startswith("2019-")]
        assert len(rows) == len(iss_passes)

    def test_no_passes_window_exits_zero(self, capsys):
        from sattrack.cli import main

        # At epoch the ISS is over the Celtic Sea, far below the Ohio horizon.
        rc = main(self.ARGS + ["--hours", "0.02"])
        out = capsys.readouterr().out
        assert rc == 0
        assert "No passes" in out

    def test_bad_station_rejected(self, capsys):
        from sattrack.cli import main

        with pytest.raises(SystemExit, match="latitude"):
            main(["passes", "--tle", str(SAMPLE_TLE_PATH), "--sat", "ISS",
                  "--lat", "95.0", "--lon", "-83.0"])
