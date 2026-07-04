"""Validation and error analysis against Skyfield.

Development tool (requires skyfield, installed via requirements-dev.txt):

    python -m sattrack.validate            # offline; writes VALIDATION_REPORT.md + JSON summary
    python -m sattrack.validate --quick    # reduced sampling (used by the test smoke)
    python -m sattrack.validate --live     # optional appendix with a fresh CelesTrak TLE (stdout)

Scope (stated in the generated report): Skyfield is an independent,
well-tested implementation for coordinate and pass-event comparison, but it
still performs SGP4/TLE propagation on the same elements. These comparisons
validate this project's coordinate transforms, look-angle math, and event
detection/refinement — they do NOT prove real-world accuracy versus
precision ephemerides.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sattrack import __version__
from sattrack.passes import GroundStation, predict_passes
from sattrack.propagate import subpoint
from sattrack.tle import TLE, load_tles

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_TLE_PATH = REPO_ROOT / "data" / "sample_tles.txt"
DEFAULT_REPORT_PATH = REPO_ROOT / "VALIDATION_REPORT.md"
DEFAULT_JSON_PATH = REPO_ROOT / "data" / "validation" / "validation_summary.json"

# ---------------------------------------------------------------------------
# Pass/fail thresholds — the single place these live. Drawn from the same
# envelope the pytest oracle tests enforce; adjust here, nowhere else.
# ---------------------------------------------------------------------------
THRESHOLDS = {
    "subpoint_ground_km_max": 5.0,   # haversine separation of sub-satellite points
    "subpoint_alt_km_max": 1.0,      # geodetic altitude difference
    "event_aos_los_s_max": 5.0,      # AOS/LOS timing difference
    "event_tca_s_max": 10.0,         # culmination timing difference (flat maximum)
    "event_max_el_deg_max": 0.3,     # max-elevation difference
}


# ------------------------------------------------------------------ helpers

def wrap_lon_diff(a_deg: float, b_deg: float) -> float:
    """Absolute longitude difference in degrees, wrapped across +/-180."""
    return abs((a_deg - b_deg + 180.0) % 360.0 - 180.0)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float,
                 radius_km: float = 6371.0) -> float:
    """Great-circle distance between two lat/lon points in km."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    h = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return 2.0 * radius_km * math.asin(math.sqrt(min(1.0, h)))


@dataclass(frozen=True)
class Stats:
    n: int
    max: float
    mean: float
    rms: float


def summarize(values: list[float]) -> Stats:
    vals = [float(v) for v in values]  # coerce numpy scalars from Skyfield
    if not vals:
        return Stats(n=0, max=0.0, mean=0.0, rms=0.0)
    return Stats(
        n=len(vals),
        max=max(vals),
        mean=statistics.fmean(vals),
        rms=math.sqrt(statistics.fmean(v * v for v in vals)),
    )


def markdown_table(headers: list[str], rows: list[list[str]]) -> str:
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join(" --- " for _ in headers) + "|"]
    out += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(out)


def _skyfield(tle: TLE):
    from skyfield.api import EarthSatellite, load

    ts = load.timescale()  # builtin data; no network
    return ts, EarthSatellite(tle.line1, tle.line2, tle.name, ts)


# -------------------------------------------------------------- comparisons

@dataclass(frozen=True)
class SubpointResult:
    label: str
    samples: int
    ground_km: Stats
    lat_deg_max: float
    lon_deg_max: float
    alt_km_max: float

    @property
    def within_thresholds(self) -> bool:
        return bool(self.ground_km.max <= THRESHOLDS["subpoint_ground_km_max"]
                    and self.alt_km_max <= THRESHOLDS["subpoint_alt_km_max"])


def compare_subpoints(tle: TLE, start: datetime, duration_minutes: float,
                      step_seconds: float, label: str) -> SubpointResult:
    """Our subpoint chain vs Skyfield's, sampled over a window."""
    from skyfield.api import wgs84

    ts, sf_sat = _skyfield(tle)
    n_steps = int(round(duration_minutes * 60.0 / step_seconds))
    ground, dlat, dlon, dalt = [], [], [], []
    for i in range(n_steps + 1):
        when = start + timedelta(seconds=i * step_seconds)
        ours = subpoint(tle, when)
        sp = wgs84.subpoint(sf_sat.at(ts.from_datetime(when)))
        ground.append(haversine_km(ours.latitude_deg, ours.longitude_deg,
                                   sp.latitude.degrees, sp.longitude.degrees))
        dlat.append(abs(ours.latitude_deg - sp.latitude.degrees))
        dlon.append(wrap_lon_diff(ours.longitude_deg, sp.longitude.degrees))
        dalt.append(abs(ours.altitude_km - sp.elevation.km))
    return SubpointResult(label=label, samples=len(ground), ground_km=summarize(ground),
                          lat_deg_max=float(max(dlat)), lon_deg_max=float(max(dlon)),
                          alt_km_max=float(max(dalt)))


@dataclass(frozen=True)
class PassResult:
    station: str
    latitude_deg: float
    longitude_deg: float
    mask_deg: float
    window_hours: float
    ours_complete: int
    skyfield_complete: int
    aos_s: Stats
    tca_s: Stats
    los_s: Stats
    max_el_deg: Stats

    @property
    def count_match(self) -> bool:
        return self.ours_complete == self.skyfield_complete

    @property
    def within_thresholds(self) -> bool:
        return bool(self.count_match
                    and self.aos_s.max <= THRESHOLDS["event_aos_los_s_max"]
                    and self.los_s.max <= THRESHOLDS["event_aos_los_s_max"]
                    and self.tca_s.max <= THRESHOLDS["event_tca_s_max"]
                    and self.max_el_deg.max <= THRESHOLDS["event_max_el_deg_max"])


def compare_passes(tle: TLE, station_name: str, lat: float, lon: float,
                   start: datetime, hours: float, mask_deg: float) -> PassResult:
    """Our AOS/TCA/LOS events vs Skyfield find_events for one scenario.

    Only complete passes are compared on both sides (window-truncated passes
    are excluded, mirroring the pytest oracle test).
    """
    from skyfield.api import wgs84

    end = start + timedelta(hours=hours)
    station = GroundStation(latitude_deg=lat, longitude_deg=lon)
    ours = [p for p in predict_passes(tle, station, start, hours=hours, min_elevation_deg=mask_deg)
            if p.aos > start and p.los < end]

    ts, sf_sat = _skyfield(tle)
    topos = wgs84.latlon(lat, lon)
    times, events = sf_sat.find_events(topos, ts.from_datetime(start), ts.from_datetime(end),
                                       altitude_degrees=mask_deg)
    triples, i = [], 0
    while i + 2 < len(events):
        if events[i] == 0 and events[i + 1] == 1 and events[i + 2] == 2:
            triples.append(tuple(times[i + k] for k in range(3)))
            i += 3
        else:
            i += 1

    d_aos, d_tca, d_los, d_el = [], [], [], []
    for p, (t_rise, t_culm, t_set) in zip(ours, triples):
        d_aos.append(abs((p.aos - t_rise.utc_datetime()).total_seconds()))
        d_tca.append(abs((p.tca - t_culm.utc_datetime()).total_seconds()))
        d_los.append(abs((p.los - t_set.utc_datetime()).total_seconds()))
        alt, _, _ = (sf_sat - topos).at(t_culm).altaz()
        d_el.append(abs(p.max_elevation_deg - alt.degrees))

    return PassResult(station=station_name, latitude_deg=lat, longitude_deg=lon,
                      mask_deg=mask_deg, window_hours=hours,
                      ours_complete=len(ours), skyfield_complete=len(triples),
                      aos_s=summarize(d_aos), tca_s=summarize(d_tca),
                      los_s=summarize(d_los), max_el_deg=summarize(d_el))


# ----------------------------------------------------------------- profiles

@dataclass(frozen=True)
class Profile:
    name: str
    subpoint_minutes: float
    subpoint_step_s: float
    age_days: tuple[float, ...]
    age_orbit_minutes: float
    age_step_s: float
    stations: tuple[tuple[str, float, float], ...]
    masks: tuple[float, ...]
    pass_hours: float


FULL_PROFILE = Profile(
    name="full",
    subpoint_minutes=24 * 60.0,
    subpoint_step_s=60.0,
    age_days=(0.0, 1.0, 3.0, 7.0, 14.0, 30.0),
    age_orbit_minutes=93.0,
    age_step_s=30.0,
    stations=(
        ("Columbus OH", 40.0, -83.0),
        ("Fairbanks AK", 64.8, -147.7),
        ("Singapore", 1.35, 103.8),
        ("Sydney", -33.9, 151.2),
    ),
    masks=(0.0, 10.0),
    pass_hours=48.0,
)

QUICK_PROFILE = Profile(
    name="quick",
    subpoint_minutes=120.0,
    subpoint_step_s=120.0,
    age_days=(0.0, 30.0),
    age_orbit_minutes=93.0,
    age_step_s=60.0,
    stations=(("Columbus OH", 40.0, -83.0),),
    masks=(10.0,),
    pass_hours=24.0,
)


@dataclass(frozen=True)
class ValidationResults:
    profile: str
    tle_name: str
    tle_epoch: datetime
    subpoint_24h: SubpointResult
    age_stress: tuple[SubpointResult, ...]
    passes: tuple[PassResult, ...]

    @property
    def all_within_thresholds(self) -> bool:
        return (self.subpoint_24h.within_thresholds
                and all(r.within_thresholds for r in self.age_stress)
                and all(r.within_thresholds for r in self.passes))


def run_validation(profile: Profile, tle: TLE | None = None) -> ValidationResults:
    if tle is None:
        tle = load_tles(SAMPLE_TLE_PATH)[0]
    start = tle.epoch

    sub = compare_subpoints(
        tle, start, profile.subpoint_minutes, profile.subpoint_step_s,
        label=f"epoch + {profile.subpoint_minutes / 60.0:g} h window @ {profile.subpoint_step_s:g} s",
    )
    ages = tuple(
        compare_subpoints(tle, start + timedelta(days=d), profile.age_orbit_minutes,
                          profile.age_step_s, label=f"epoch + {d:g} d")
        for d in profile.age_days
    )
    passes = tuple(
        compare_passes(tle, name, lat, lon, start, profile.pass_hours, mask)
        for (name, lat, lon) in profile.stations
        for mask in profile.masks
    )
    return ValidationResults(profile=profile.name, tle_name=tle.name, tle_epoch=tle.epoch,
                             subpoint_24h=sub, age_stress=ages, passes=passes)


# ------------------------------------------------------------------- output

def _fmt(x: float, digits: int) -> str:
    return f"{x:.{digits}f}"


def render_markdown(res: ValidationResults) -> str:
    t = THRESHOLDS
    sub = res.subpoint_24h
    lines: list[str] = []
    a = lines.append

    a(f"# Validation Report — sattrack {__version__}")
    a("")
    a("Generated by `python -m sattrack.validate` from the bundled deterministic")
    a(f"TLE (`data/sample_tles.txt`: {res.tle_name}, epoch {res.tle_epoch:%Y-%m-%d %H:%M:%S} UTC).")
    a("Fully offline and reproducible: rerunning the command regenerates this file")
    a("byte-for-byte. Reference implementation: [Skyfield](https://rhodesmill.org/skyfield/).")
    a("")
    a("## What this validates / what this does not validate")
    a("")
    a("Skyfield is an independent, well-tested implementation used here as a")
    a("reference for coordinate and pass-event comparison — but it still performs")
    a("SGP4/TLE-based propagation on the same element sets as this project.")
    a("")
    a("**Validated by this report** (measured, tables below):")
    a("")
    a("- TEME → ECEF (GMST) → WGS84 geodetic sub-point chain (`sattrack/propagate.py`)")
    a("- SEZ look-angle geometry and AOS/TCA/LOS event search + refinement (`sattrack/passes.py`)")
    a("- Numerical stability of the chain when propagating far from the TLE epoch")
    a("")
    a("**Validated elsewhere:** API and CLI outputs are asserted equal to the")
    a("library functions in `tests/test_api.py` and `tests/test_passes.py`, so the")
    a("numbers here apply to every interface.")
    a("")
    a("**NOT validated:** real-world satellite truth. Both implementations share the")
    a("SGP4 model, so agreement below says nothing about SGP4-vs-reality error.")
    a("Known limits from the literature (cited, not measured here): SGP4 is accurate")
    a("to roughly km level at the TLE epoch versus precision ephemerides, degrading")
    a("by km per day as the TLE ages — for the ISS (low altitude, drag, reboosts)")
    a("often faster. Operational use demands fresh elements (`sattrack fetch`).")
    a("")
    a("## A. Sub-satellite point agreement")
    a("")
    a(f"{sub.samples} samples over {sub.label}.")
    a("")
    a(markdown_table(
        ["Metric", "Max", "Mean", "RMS", "Threshold"],
        [["Ground separation (km)", _fmt(sub.ground_km.max, 3), _fmt(sub.ground_km.mean, 3),
          _fmt(sub.ground_km.rms, 3), f"max ≤ {t['subpoint_ground_km_max']:g}"],
         ["abs Δlatitude (deg)", _fmt(sub.lat_deg_max, 5), "—", "—", "—"],
         ["abs Δlongitude (deg, wrapped)", _fmt(sub.lon_deg_max, 5), "—", "—", "—"],
         ["abs Δaltitude (km)", _fmt(sub.alt_km_max, 4), "—", "—", f"max ≤ {t['subpoint_alt_km_max']:g}"]],
    ))
    a("")
    a("## B. TLE-age chain stress test")
    a("")
    a("One orbit sampled at each offset from the TLE epoch. **This is a numerical")
    a("stress test of the coordinate chain, not an accuracy claim**: it shows our")
    a("transforms keep tracking Skyfield's regardless of propagation age. Real ISS")
    a("TLEs degrade badly at these ages (drag, reboosts) — never propagate a")
    a("month-old ISS TLE and trust the result.")
    a("")
    a(markdown_table(
        ["TLE age", "Samples", "Max ground sep (km)", "Max abs Δalt (km)"],
        [[r.label, str(r.samples), _fmt(r.ground_km.max, 3), _fmt(r.alt_km_max, 4)]
         for r in res.age_stress],
    ))
    a("")
    a("## C. Pass-event agreement (vs Skyfield `find_events`)")
    a("")
    a(f"Window: {res.passes[0].window_hours:g} h from the TLE epoch;")
    a("complete passes only (window-truncated passes excluded on both sides).")
    a("")
    a(markdown_table(
        ["Station", "Mask", "Passes (ours/Skyfield)", "Max ΔAOS s", "Max ΔTCA s",
         "Max ΔLOS s", "Max Δmax-el °"],
        [[f"{p.station} ({p.latitude_deg:g}, {p.longitude_deg:g})", f"{p.mask_deg:g}°",
          f"{p.ours_complete}/{p.skyfield_complete}", _fmt(p.aos_s.max, 2), _fmt(p.tca_s.max, 2),
          _fmt(p.los_s.max, 2), _fmt(p.max_el_deg.max, 3)]
         for p in res.passes],
    ))
    a("")
    a(f"Thresholds: AOS/LOS ≤ {t['event_aos_los_s_max']:g} s, TCA ≤ {t['event_tca_s_max']:g} s,")
    a(f"max-elevation ≤ {t['event_max_el_deg_max']:g}°, and pass counts must match.")
    a("")
    a("## D. Error sources")
    a("")
    a("- **TLE age (dominant in the real world).** SGP4 predictions degrade by km per")
    a("  day away from the element epoch (literature value); ISS is worse than most")
    a("  due to drag and unpredictable reboosts. The CLI/API flag `stale_tle` at 7 days.")
    a("- **SGP4 model limits.** An analytic mean-element theory: ~km-level accuracy at")
    a("  epoch versus precision ephemerides even with a fresh TLE (literature value).")
    a("- **Drag / B\\* uncertainty.** B\\* is a fitted parameter; density variations make")
    a("  along-track error grow fastest.")
    a("- **UT1 ≈ UTC** in our GMST rotation: |UT1−UTC| < 0.9 s → up to ~0.4 km of")
    a("  ground-track longitude; the dominant *measured* contributor in table A.")
    a("- **Polar motion neglected**: ~10 m class.")
    a("- **Refraction ignored**: ~0.5° lift at the horizon → seconds of AOS/LOS timing")
    a("  at low masks; negligible at a 10° mask.")
    a("- **Elevation-mask and visibility conventions.** We predict *geometric* passes")
    a("  above a configurable mask. Public predictors differ: Heavens-Above 'visible")
    a("  passes' additionally require a sunlit satellite and a dark site; N2YO lists")
    a("  horizon-to-horizon radio passes. Compare like with like (use `--min-elevation 0`")
    a("  for horizon AOS/LOS; expect *visible*-pass lists to be a subset of ours).")
    a("")
    a("## Verdict")
    a("")
    verdict = "**PASS** — all scenarios within thresholds." if res.all_within_thresholds \
        else "**FAIL** — one or more scenarios exceeded thresholds (see tables)."
    a(verdict)
    a("")
    a("## Reproduce")
    a("")
    a("```powershell")
    a(".venv\\Scripts\\python.exe -m sattrack.validate            # this report + JSON summary")
    a(".venv\\Scripts\\python.exe -m sattrack.validate --quick    # reduced sampling")
    a(".venv\\Scripts\\python.exe -m sattrack.validate --live     # optional: fresh-TLE spot check (network)")
    a("```")
    a("")
    return "\n".join(lines)


def _stats_dict(s: Stats, digits: int) -> dict:
    return {"n": s.n, "max": round(s.max, digits), "mean": round(s.mean, digits),
            "rms": round(s.rms, digits)}


def to_json_dict(res: ValidationResults) -> dict:
    def sub_dict(r: SubpointResult) -> dict:
        return {
            "label": r.label,
            "samples": r.samples,
            "ground_km": _stats_dict(r.ground_km, 4),
            "lat_deg_max": round(r.lat_deg_max, 5),
            "lon_deg_max": round(r.lon_deg_max, 5),
            "alt_km_max": round(r.alt_km_max, 4),
            "within_thresholds": r.within_thresholds,
        }

    return {
        "sattrack_version": __version__,
        "profile": res.profile,
        "tle": {"name": res.tle_name, "epoch": res.tle_epoch.isoformat()},
        "thresholds": THRESHOLDS,
        "subpoint": sub_dict(res.subpoint_24h),
        "tle_age_stress": [sub_dict(r) for r in res.age_stress],
        "passes": [{
            "station": p.station,
            "latitude_deg": p.latitude_deg,
            "longitude_deg": p.longitude_deg,
            "mask_deg": p.mask_deg,
            "window_hours": p.window_hours,
            "ours_complete": p.ours_complete,
            "skyfield_complete": p.skyfield_complete,
            "count_match": p.count_match,
            "aos_s": _stats_dict(p.aos_s, 3),
            "tca_s": _stats_dict(p.tca_s, 3),
            "los_s": _stats_dict(p.los_s, 3),
            "max_el_deg": _stats_dict(p.max_el_deg, 4),
            "within_thresholds": p.within_thresholds,
        } for p in res.passes],
        "all_within_thresholds": res.all_within_thresholds,
    }


def _print_summary(res: ValidationResults) -> None:
    sub = res.subpoint_24h
    print(f"sattrack {__version__} validation ({res.profile} profile) vs Skyfield")
    print(f"  TLE: {res.tle_name}, epoch {res.tle_epoch:%Y-%m-%d %H:%M:%S} UTC")
    print(f"  A. subpoint ({sub.label}): max ground sep {sub.ground_km.max:.3f} km, "
          f"max |dalt| {sub.alt_km_max:.3f} km  [{'OK' if sub.within_thresholds else 'FAIL'}]")
    worst_age = max(res.age_stress, key=lambda r: r.ground_km.max)
    print(f"  B. age stress (chain only): worst {worst_age.label} -> "
          f"max ground sep {worst_age.ground_km.max:.3f} km "
          f"[{'OK' if all(r.within_thresholds for r in res.age_stress) else 'FAIL'}]")
    for p in res.passes:
        status = "OK" if p.within_thresholds else "FAIL"
        print(f"  C. passes {p.station} mask {p.mask_deg:g}: {p.ours_complete}/{p.skyfield_complete}, "
              f"max dAOS {p.aos_s.max:.2f} s, dTCA {p.tca_s.max:.2f} s, dLOS {p.los_s.max:.2f} s, "
              f"dEl {p.max_el_deg.max:.3f} deg  [{status}]")
    print(f"  verdict: {'PASS' if res.all_within_thresholds else 'FAIL'}")


def _run_live(lat: float, lon: float) -> None:
    """Optional live spot-check with a fresh CelesTrak ISS TLE (stdout only)."""
    from sattrack.tle import fetch_group, select_satellite

    print("\n--- live spot-check (fresh CelesTrak elements) ---")
    path = fetch_group("stations")
    iss = select_satellite(load_tles(path), norad_id=25544)
    now = datetime.now(timezone.utc)
    print(f"TLE: {iss.name}, epoch {iss.epoch:%Y-%m-%d %H:%M:%S} UTC "
          f"(age {iss.age_days(now):+.2f} d)")

    sub = compare_subpoints(iss, now, 93.0, 60.0, label="now + 1 orbit")
    print(f"chain vs Skyfield on current TLE: max ground sep {sub.ground_km.max:.3f} km, "
          f"max |dalt| {sub.alt_km_max:.3f} km")

    station = GroundStation(latitude_deg=lat, longitude_deg=lon)
    passes = predict_passes(iss, station, now, hours=24.0, min_elevation_deg=10.0)
    print(f"next 24 h over ({lat:g}, {lon:g}), mask 10 deg — compare qualitatively "
          f"against Heavens-Above/N2YO for the same site:")
    print("note: Heavens-Above 'visible passes' require a sunlit satellite + dark "
          "site and will be a SUBSET of these geometric passes")
    for p in passes:
        print(f"  AOS {p.aos:%Y-%m-%d %H:%M:%S}Z az {p.aos_azimuth_deg:5.1f}  "
              f"maxEl {p.max_elevation_deg:5.1f} @ {p.tca:%H:%M:%S}Z  "
              f"LOS {p.los:%H:%M:%S}Z az {p.los_azimuth_deg:5.1f}  dur {p.duration}")
    if not passes:
        print("  (no passes above 10 deg in the next 24 h)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sattrack.validate",
                                     description="Validate sattrack against Skyfield and write the report.")
    parser.add_argument("--quick", action="store_true", help="reduced sampling profile")
    parser.add_argument("--out", type=Path, default=DEFAULT_REPORT_PATH,
                        help="markdown report path (default: VALIDATION_REPORT.md)")
    parser.add_argument("--json-out", type=Path, default=DEFAULT_JSON_PATH,
                        help="JSON summary path (default: data/validation/validation_summary.json)")
    parser.add_argument("--live", action="store_true",
                        help="also run a live spot-check with fresh CelesTrak elements (stdout only)")
    parser.add_argument("--lat", type=float, default=40.0, help="live spot-check station latitude")
    parser.add_argument("--lon", type=float, default=-83.0, help="live spot-check station longitude")
    args = parser.parse_args(argv)

    profile = QUICK_PROFILE if args.quick else FULL_PROFILE
    results = run_validation(profile)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render_markdown(results), encoding="utf-8", newline="\n")
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(to_json_dict(results), indent=2, sort_keys=True) + "\n",
                             encoding="utf-8", newline="\n")

    _print_summary(results)
    print(f"  wrote {args.out} and {args.json_out}")

    if args.live:
        try:
            _run_live(args.lat, args.lon)
        except Exception as exc:  # network failures must not fail the offline run
            print(f"live spot-check skipped: {exc}", file=sys.stderr)

    return 0 if results.all_within_thresholds else 1


if __name__ == "__main__":
    raise SystemExit(main())
