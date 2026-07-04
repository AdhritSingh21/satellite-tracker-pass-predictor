"""Tests for the validation helpers and the quick-profile end-to-end smoke.

Offline-only: the smoke runs the QUICK profile against the bundled sample TLE
with Skyfield's builtin timescale — no network.
"""

import json
import math

import pytest

from sattrack.validate import (
    QUICK_PROFILE,
    THRESHOLDS,
    haversine_km,
    markdown_table,
    render_markdown,
    run_validation,
    summarize,
    to_json_dict,
    wrap_lon_diff,
)


class TestHelpers:
    def test_haversine_known_values(self):
        # one degree of longitude along the equator
        assert haversine_km(0.0, 0.0, 0.0, 1.0) == pytest.approx(111.195, abs=0.01)
        assert haversine_km(40.0, -83.0, 40.0, -83.0) == 0.0
        # antipodal points: half the circumference
        assert haversine_km(0.0, 0.0, 0.0, 180.0) == pytest.approx(math.pi * 6371.0, rel=1e-6)

    def test_wrap_lon_diff(self):
        assert wrap_lon_diff(179.9, -179.9) == pytest.approx(0.2)
        assert wrap_lon_diff(-179.9, 179.9) == pytest.approx(0.2)
        assert wrap_lon_diff(10.0, 10.0) == 0.0
        assert wrap_lon_diff(-90.0, 90.0) == pytest.approx(180.0)

    def test_summarize(self):
        s = summarize([3.0, 4.0])
        assert s.n == 2
        assert s.max == 4.0
        assert s.mean == pytest.approx(3.5)
        assert s.rms == pytest.approx(math.sqrt(12.5))
        empty = summarize([])
        assert empty.n == 0 and empty.max == 0.0

    def test_markdown_table(self):
        table = markdown_table(["A", "B"], [["1", "2"], ["3", "4"]])
        lines = table.splitlines()
        assert lines[0] == "| A | B |"
        assert lines[1] == "| --- | --- |"
        assert lines[2] == "| 1 | 2 |"
        assert len(lines) == 4


@pytest.fixture(scope="module")
def quick_results():
    return run_validation(QUICK_PROFILE)


class TestQuickValidation:
    def test_all_scenarios_within_thresholds(self, quick_results):
        assert quick_results.subpoint_24h.ground_km.max <= THRESHOLDS["subpoint_ground_km_max"]
        assert quick_results.subpoint_24h.alt_km_max <= THRESHOLDS["subpoint_alt_km_max"]
        for age in quick_results.age_stress:
            assert age.within_thresholds, age.label
        for p in quick_results.passes:
            assert p.count_match, p.station
            assert p.within_thresholds, p.station
        assert quick_results.all_within_thresholds

    def test_report_structure(self, quick_results):
        text = render_markdown(quick_results)
        for heading in (
            "What this validates / what this does not validate",
            "Sub-satellite point agreement",
            "TLE-age chain stress test",
            "Pass-event agreement",
            "Error sources",
            "Reproduce",
        ):
            assert heading in text
        assert "stress test of the coordinate chain, not an accuracy claim" in text
        assert "**PASS**" in text

    def test_json_round_trip(self, quick_results, tmp_path):
        payload = to_json_dict(quick_results)
        path = tmp_path / "summary.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        back = json.loads(path.read_text(encoding="utf-8"))
        assert back["all_within_thresholds"] is True
        assert back["thresholds"] == THRESHOLDS
        assert back["subpoint"]["samples"] == quick_results.subpoint_24h.samples
        assert len(back["passes"]) == len(quick_results.passes)
        assert {p["station"] for p in back["passes"]} == {p.station for p in quick_results.passes}
