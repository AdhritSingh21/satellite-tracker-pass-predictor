"""FastAPI endpoint tests via TestClient.

Offline-only: every request passes tle_file=data/sample_tles.txt explicitly,
so neither the group= parameter nor the CelesTrak fallback is ever exercised.
Response values are checked for equality against the library functions the
endpoints wrap — no re-derived math.
"""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

import sattrack
from sattrack.api import app
from sattrack.passes import GroundStation, predict_passes
from sattrack.propagate import subpoint

SAMPLE = "data/sample_tles.txt"
EPOCH_ISO = "2019-12-09T16:38:29"
EPOCH = datetime(2019, 12, 9, 16, 38, 29, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(app)


def iso(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


class TestHealthAndDocs:
    def test_health(self, client):
        r = client.get("/health")
        assert r.status_code == 200
        body = r.json()
        assert body["status"] == "ok"
        assert body["service"] == "sattrack"
        assert body["version"] == sattrack.__version__

    def test_openapi_lists_all_endpoints(self, client):
        r = client.get("/openapi.json")
        assert r.status_code == 200
        paths = r.json()["paths"]
        for p in ("/health", "/satellites", "/track/{norad_id}", "/passes"):
            assert p in paths


class TestSatellites:
    def test_lists_sample_file(self, client, iss):
        r = client.get("/satellites", params={"tle_file": SAMPLE})
        assert r.status_code == 200
        body = r.json()
        assert body["source"] == SAMPLE
        assert body["count"] == 1
        s = body["satellites"][0]
        assert s["name"] == "ISS (ZARYA)"
        assert s["norad_id"] == 25544
        assert s["intl_designator"] == "98067A"
        assert s["inclination_deg"] == pytest.approx(iss.inclination_deg)
        assert s["period_minutes"] == pytest.approx(iss.period_minutes)
        assert iso(s["epoch"]) == iss.epoch

    def test_missing_file_is_404(self, client):
        r = client.get("/satellites", params={"tle_file": "data/nonexistent.tle"})
        assert r.status_code == 404

    def test_file_outside_data_dir_is_400(self, client):
        r = client.get("/satellites", params={"tle_file": "README.md"})
        assert r.status_code == 400
        assert "data" in r.json()["detail"]

    def test_both_sources_is_400(self, client):
        r = client.get("/satellites", params={"tle_file": SAMPLE, "group": "stations"})
        assert r.status_code == 400


class TestTrack:
    PARAMS = {"tle_file": SAMPLE, "start": EPOCH_ISO, "minutes": 90, "step_seconds": 60}

    def test_track_matches_library(self, client, iss):
        r = client.get("/track/25544", params=self.PARAMS)
        assert r.status_code == 200
        body = r.json()
        assert body["satellite"]["norad_id"] == 25544
        assert body["stale_tle"] is False
        assert len(body["points"]) == 91

        expected = subpoint(iss, EPOCH)
        first = body["points"][0]
        assert iso(first["time"]) == expected.time
        assert first["latitude_deg"] == pytest.approx(expected.latitude_deg)
        assert first["longitude_deg"] == pytest.approx(expected.longitude_deg)
        assert first["altitude_km"] == pytest.approx(expected.altitude_km)

    def test_unknown_norad_id_is_404(self, client):
        r = client.get("/track/99999", params=self.PARAMS)
        assert r.status_code == 404
        assert "25544" in r.json()["detail"]

    def test_bad_start_is_400(self, client):
        r = client.get("/track/25544", params={**self.PARAMS, "start": "not-a-date"})
        assert r.status_code == 400

    def test_zero_step_is_422(self, client):
        r = client.get("/track/25544", params={**self.PARAMS, "step_seconds": 0})
        assert r.status_code == 422

    def test_point_cap_is_422(self, client):
        r = client.get("/track/25544",
                       params={**self.PARAMS, "minutes": 10080, "step_seconds": 1})
        assert r.status_code == 422
        assert "points" in r.json()["detail"]

    def test_old_tle_sets_stale_flag(self, client):
        late = (EPOCH + timedelta(days=30)).isoformat()
        r = client.get("/track/25544", params={**self.PARAMS, "start": late})
        assert r.status_code == 200
        assert r.json()["stale_tle"] is True


class TestPasses:
    PARAMS = {"tle_file": SAMPLE, "norad_id": 25544, "lat": 40.0, "lon": -83.0,
              "start": EPOCH_ISO, "hours": 24}

    def test_passes_match_library(self, client, iss):
        r = client.get("/passes", params=self.PARAMS)
        assert r.status_code == 200
        body = r.json()
        expected = predict_passes(iss, GroundStation(40.0, -83.0), EPOCH, hours=24.0)
        assert body["count"] == len(body["passes"]) == len(expected)
        for got, want in zip(body["passes"], expected):
            assert iso(got["aos"]) == want.aos
            assert iso(got["tca"]) == want.tca
            assert iso(got["los"]) == want.los
            assert got["max_elevation_deg"] == pytest.approx(want.max_elevation_deg)
            assert got["duration"] == want.duration
            assert iso(got["aos"]) < iso(got["tca"]) < iso(got["los"])
        assert body["station"]["latitude_deg"] == 40.0
        assert body["satellite"]["norad_id"] == 25544

    def test_name_selector_matches_norad_selector(self, client):
        by_id = client.get("/passes", params=self.PARAMS).json()
        params = {k: v for k, v in self.PARAMS.items() if k != "norad_id"}
        by_name = client.get("/passes", params={**params, "sat": "ISS"}).json()
        assert by_name["passes"] == by_id["passes"]

    def test_bad_latitude_is_422(self, client):
        r = client.get("/passes", params={**self.PARAMS, "lat": 95.0})
        assert r.status_code == 422

    def test_no_selector_is_400(self, client):
        params = {k: v for k, v in self.PARAMS.items() if k != "norad_id"}
        r = client.get("/passes", params=params)
        assert r.status_code == 400
        assert "selector" in r.json()["detail"]

    def test_unknown_name_is_404(self, client):
        params = {k: v for k, v in self.PARAMS.items() if k != "norad_id"}
        r = client.get("/passes", params={**params, "sat": "NOPE"})
        assert r.status_code == 404
