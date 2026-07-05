# Sattrack — Satellite Tracker & Pass Predictor

[![CI](https://github.com/AdhritSingh21/satellite-tracker-pass-predictor/actions/workflows/ci.yml/badge.svg)](https://github.com/AdhritSingh21/satellite-tracker-pass-predictor/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

SGP4 satellite tracking and ground-station pass prediction: a Python library +
CLI + FastAPI backend + React/Leaflet dashboard, cross-validated against
[Skyfield](https://rhodesmill.org/skyfield/).

![Sattrack dashboard: ISS ground track on a world map with ground-station marker and a six-row pass table](docs/screenshots/dashboard-overview.png)

## Overview

Sattrack pulls public two-line element sets (TLEs) from CelesTrak (with a
local cache), propagates orbits with SGP4, converts the results through a
hand-implemented TEME → ECEF → WGS84 chain, and produces timestamped ground
tracks and ground-station pass predictions (AOS, culmination/TCA with max
elevation, LOS, duration, azimuths). The same core library drives a CLI, a
FastAPI backend, and a React map dashboard.

Two properties matter throughout: **reproducibility** — every test and the
default demo run offline against a bundled 2019 ISS TLE, so results are
deterministic on any machine — and **honest validation**: a committed,
byte-reproducible [validation report](VALIDATION_REPORT.md) quantifies
agreement with Skyfield and states plainly what that does and does not prove.

## Architecture

```mermaid
flowchart LR
    CT["CelesTrak GP API"] -- "fetch + 6 h cache" --> TLE["tle.py<br/>parse + checksum validate"]
    FIX["data/sample_tles.txt<br/>deterministic fixture"] --> TLE
    TLE --> SGP4["propagate.py<br/>SGP4 &rarr; TEME state"]
    SGP4 --> FRAME["GMST-1982 &rarr; ECEF<br/>&rarr; WGS84 geodetic"]
    FRAME --> GT["ground track<br/>lat / lon / alt"]
    FRAME --> SEZ["passes.py<br/>SEZ az / el / range"]
    SEZ --> EV["pass search<br/>AOS / TCA / LOS"]
    GT --> CLI["cli.py<br/>fetch list track passes"]
    EV --> CLI
    GT --> API["api.py FastAPI<br/>/satellites /track /passes"]
    EV --> API
    API --> DASH["dashboard/<br/>React + Vite + Leaflet"]
    FRAME -.-> VAL["validate.py<br/>vs Skyfield"]
    EV -.-> VAL
    VAL -.-> REP["VALIDATION_REPORT.md<br/>validation_summary.json"]
```

```
sattrack/tle.py         TLE fetch (CelesTrak GP API), cache, parse + checksum validation
sattrack/propagate.py   SGP4 wrapper, GMST, TEME→ECEF→WGS84 geodetic (both directions)
sattrack/passes.py      ground station, SEZ look angles, AOS/TCA/LOS pass search
sattrack/cli.py         fetch / list / track / passes subcommands
sattrack/api.py         FastAPI app: /health /satellites /track/{id} /passes
sattrack/validate.py    validation vs Skyfield → VALIDATION_REPORT.md + JSON summary
dashboard/              React/Vite/TS dashboard: Leaflet map + pass table
data/sample_tles.txt    static fixture for offline deterministic tests and demos
tests/                  pytest suite (65 tests, fully offline)
```

## Quickstart

Windows / Python 3.11 / Node 18+ shown; everything is plain `venv` + `npm`.

### Setup

```powershell
cd satellite-tracker
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
```

### CLI (offline, deterministic)

```powershell
.venv\Scripts\python.exe -m sattrack list --tle data\sample_tles.txt
.venv\Scripts\python.exe -m sattrack track --tle data\sample_tles.txt --sat ISS --start 2019-12-09T16:38:29 --duration 93 --step 60
.venv\Scripts\python.exe -m sattrack passes --tle data\sample_tles.txt --sat ISS --lat 40.0 --lon -83.0 --start 2019-12-09T16:38:29 --hours 24
```

The `passes` command prints one row per pass (AOS time/azimuth, TCA, max
elevation, LOS time/azimuth, duration); `--min-elevation` sets the mask
(default 10°, use 0 for horizon-to-horizon), `--csv` exports a track.

**Optional (needs internet):** fetch fresh elements and track the real ISS now —
TLEs are cached in `data\cache\` and re-downloaded only when older than 6 h:

```powershell
.venv\Scripts\python.exe -m sattrack fetch --group stations
.venv\Scripts\python.exe -m sattrack track --tle data\cache\stations.tle --norad 25544
.venv\Scripts\python.exe -m sattrack passes --tle data\cache\stations.tle --norad 25544 --lat 40.0 --lon -83.0
```

### API

```powershell
.venv\Scripts\python.exe -m uvicorn sattrack.api:app --reload --port 8000
```

Interactive OpenAPI docs: <http://127.0.0.1:8000/docs>. Offline examples:

```text
http://127.0.0.1:8000/health
http://127.0.0.1:8000/satellites?tle_file=data/sample_tles.txt
http://127.0.0.1:8000/track/25544?tle_file=data/sample_tles.txt&start=2019-12-09T16:38:29&minutes=90&step_seconds=60
http://127.0.0.1:8000/passes?tle_file=data/sample_tles.txt&norad_id=25544&lat=40&lon=-83&start=2019-12-09T16:38:29&hours=24
```

Omit `tle_file` to use the cached CelesTrak `stations` group (or `group=<name>`).
Responses are flat JSON with stable field names; errors use `{"detail": "..."}`
(400 bad input, 404 unknown satellite/file, 422 out-of-range or failed
propagation, 503 CelesTrak unreachable). `tle_file` is restricted to the
project `data\` directory; `stale_tle` flags elements older than 7 days.
CORS admits only the localhost Vite dev origins.

### Dashboard

One-time: `cd dashboard; npm install`. Then, in two terminals:

```powershell
.venv\Scripts\python.exe -m uvicorn sattrack.api:app --reload --port 8000   # terminal 1
cd dashboard; npm run dev                                                    # terminal 2
```

Open <http://localhost:5173> and follow the demo workflow (fully offline —
the default source is the bundled sample and the start time auto-fills with
its epoch):

1. TLE source: *Bundled sample (offline, 2019)* → ISS auto-selected, start
   prefilled to `2019-12-09T16:38:29`.
2. Ground station: 40.0 / −83.0 / 0 (defaults).
3. **COMPUTE** → the map draws the ground track (split correctly at the
   antimeridian) with the ground-station marker, and the pass table lists
   exactly 6 passes — the same numbers the CLI and API produce.

Map tiles (Carto dark) need internet; without them a notice appears but
controls, track/station layers, and the pass table keep working. The stale-TLE
banner, error banner (try a malformed start time), and no-pass empty state are
all live behaviors, not mockups.

### Tests

```powershell
.venv\Scripts\python.exe -m pytest        # 65 backend tests, no network
cd dashboard; npm test; npm run build     # 16 vitest tests + production build
```

Backend tests cover TLE parsing/validation, propagation sanity, topocentric
geometry, pass structure and refinement, API endpoints (TestClient, compared
for equality with direct library calls), and Skyfield cross-validation.

## Validation & error analysis

`python -m sattrack.validate` regenerates [VALIDATION_REPORT.md](VALIDATION_REPORT.md)
and [data/validation/validation_summary.json](data/validation/validation_summary.json)
byte-for-byte, offline, from the bundled TLE. Measured results:

| Check (vs Skyfield) | Result | Threshold |
| --- | --- | --- |
| Sub-satellite point, 24 h @ 60 s | max 0.080 km (mean 0.066 km) | ≤ 5 km |
| Chain stress at TLE age +30 d | max 0.083 km | ≤ 5 km |
| Pass counts, 8 station/mask scenarios | 71/71 passes, 8/8 scenarios match | exact |
| AOS / LOS timing | ≤ 0.27 s | ≤ 5 s |
| TCA timing | ≤ 0.11 s | ≤ 10 s |
| Max-elevation difference | ≤ 0.006° | ≤ 0.3° |

Thresholds are pinned in one place (`THRESHOLDS` in `sattrack/validate.py`).

**Scope, honestly:** Skyfield is an independent implementation for
coordinate/pass-event comparison, but it propagates the same SGP4/TLE model.
These numbers validate this project's frame transforms, look-angle math, and
event detection — **not** real-world accuracy versus precision ephemerides.
See the report's "What this validates / what this does not validate" section.

```powershell
.venv\Scripts\python.exe -m sattrack.validate            # full run → report + JSON
.venv\Scripts\python.exe -m sattrack.validate --quick    # reduced sampling
.venv\Scripts\python.exe -m sattrack.validate --live     # optional: fresh-TLE spot check (network)
```

The `--live` mode prints current-ISS passes formatted for qualitative
comparison against Heavens-Above/N2YO (their *visible*-pass lists are a subset
of geometric passes — the report explains the conventions).

## How the math works

1. **SGP4** (via the [`sgp4`](https://pypi.org/project/sgp4/) library, the
   standard NORAD implementation) turns a TLE into position/velocity in the
   TEME inertial frame.
2. **TEME → ECEF**: rotation through GMST (IAU-1982 polynomial; Vallado,
   *Fundamentals of Astrodynamics and Applications*, 4th ed., Algorithm 15).
3. **ECEF → geodetic**: iterative WGS84 solution, with the altitude computed
   in the `p·cosφ + z·sinφ − a·W` form that stays well-conditioned at the poles.
4. **Pass prediction**: station geodetic → ECEF, satellite-minus-station slant
   vector rotated into the local SEZ frame (Vallado §4.4) for azimuth/
   elevation/range; a 30 s coarse elevation scan brackets mask crossings
   (a LEO pass lasts minutes, so the scan cannot skip one), bisection refines
   AOS/LOS to 0.1 s, golden-section search finds the culmination.

## Limitations & caveats

- **TLE age dominates real error.** SGP4 degrades by km per day from the
  element epoch — worse for the ISS (drag, reboosts). Everything surfaces a
  `stale_tle` warning at 7 days; fetch fresh elements for real use.
- **UT1 ≈ UTC** in GMST (< 0.9 s → ≲ 0.4 km ground-track longitude; the
  dominant measured contributor in the validation tables).
- **Polar motion neglected** (~10 m) and **refraction ignored** (~0.5° at the
  horizon → seconds of AOS/LOS timing at low masks).
- **Geometric passes, not visibility predictions**: no sunlit-satellite or
  dark-site check, so optical trackers' "visible pass" lists are subsets.
- Defaults are tuned for LEO; deep-space (SDP4) objects propagate but the
  30 s pass-scan default assumes LEO pass durations.

## Engineering relevance

This project exercises the core loop of flight dynamics and ground-segment
work: ingesting and sanity-checking orbital elements (checksums, epochs,
staleness), propagating with the operational-standard SGP4 model, moving
rigorously between reference frames (TEME, ECEF, WGS84 geodetic, topocentric
SEZ), and turning state vectors into the product operators actually use —
pass schedules with AOS/TCA/LOS and look angles for antenna pointing. The
validation workflow reflects how real flight-dynamics software is qualified:
compare against an independent reference, pin tolerances, publish the error
budget, and be explicit about what a comparison can and cannot claim. The
same pattern (deterministic fixtures, offline tests, honest caveats) is what
makes tracking, conjunction-screening, and mission-planning tools trustworthy
in aerospace/defense settings.

Resume bullets and interview talking points: [PORTFOLIO_NOTES.md](PORTFOLIO_NOTES.md).

## Project plan

Milestone history and acceptance criteria: [PROJECT_PLAN.md](PROJECT_PLAN.md).
