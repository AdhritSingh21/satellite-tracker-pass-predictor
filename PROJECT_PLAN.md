# Satellite Tracker and Pass Predictor — Project Plan

A flight-dynamics portfolio project: pull public TLEs from CelesTrak, propagate
satellite orbits with SGP4, predict visible passes over a ground station, and
render ground tracks on a map. Target audience: satellite / aerospace / defense
flight-dynamics and satellite-operations roles.

## Stack

- Python 3.11, [sgp4](https://pypi.org/project/sgp4/) for propagation
- pytest for tests (with Skyfield as an independent cross-validation oracle)
- FastAPI backend (Milestone 3)
- React + Vite dashboard with map (Milestone 4)
- Public TLEs from CelesTrak GP API; no paid APIs

## Folder structure

```
satellite-tracker/
├── PROJECT_PLAN.md          # this file
├── README.md                # run commands, math notes, accuracy caveats
├── requirements.txt         # runtime deps (sgp4, requests)
├── requirements-dev.txt     # pytest, skyfield (validation oracle)
├── data/
│   ├── sample_tles.txt      # bundled static fixture (offline, deterministic)
│   └── cache/               # CelesTrak downloads (gitignored)
├── sattrack/                # core library + CLI
│   ├── tle.py               # fetch, cache, parse, validate TLEs
│   ├── propagate.py         # SGP4 + TEME → ECEF → WGS84 geodetic
│   ├── passes.py            # ground station, look angles, pass search (M2)
│   ├── cli.py               # fetch / list / track / passes subcommands
│   └── api.py               # FastAPI app (M3)
├── tests/
└── dashboard/               # React/Vite app (M4)
```

## Engineering rules

- Orbital math comes from established sources: SGP4 via the `sgp4` library,
  TEME→ECEF via the GMST-1982 rotation (Vallado), WGS84 geodetic conversion.
  Every hand-implemented transform is cross-validated against Skyfield in tests.
- **Honest results policy:** every number reported in the README must be
  reproducible from a command in this repo. Accuracy limitations (TLE age,
  UTC≈UT1 approximation, no polar motion) are documented, not hidden.
- Tests run offline against the bundled sample TLE; network fetch is exercised
  manually / in integration, never required by pytest.
- Milestones land one at a time; tests must pass before a milestone is called
  complete.

## Milestones

### M0 — Scaffold and plan ✅ (this document)
**Acceptance:** folder structure exists, PROJECT_PLAN.md committed, git repo
initialized with .gitignore.

### M1 — Backend/CLI MVP: TLE ingestion + SGP4 propagation ✅
- Fetch TLE groups from CelesTrak with a local file cache (max-age + `--force`).
- Parse TLEs: name, NORAD ID, intl designator, epoch, inclination, RAAN,
  eccentricity, mean motion; validate line format and checksums.
- Propagate a selected satellite with SGP4; convert TEME → ECEF (GMST rotation)
  → WGS84 latitude/longitude/altitude.
- CLI: `fetch`, `list`, `track` (prints timestamped lat/lon/alt table,
  optional CSV export).
- **Acceptance:** `pytest` passes offline; TLE parsing tests (fields, epoch,
  checksums, malformed input); propagation smoke tests (altitude/inclination/
  speed sanity at epoch); subpoint cross-check vs Skyfield within tolerance
  (lat ≤ 0.02°, lon ≤ 0.05°, alt ≤ 1 km); README documents exact run commands.

### M2 — Ground-station pass prediction ✅
- ECEF → topocentric SEZ (azimuth/elevation/range) for a user-supplied
  ground-station lat/lon/alt.
- Scan + refine to find rise time, culmination (max elevation), set time;
  configurable min-elevation mask.
- CLI: `passes --lat --lon --alt --hours N`.
- **Acceptance:** pass list for ISS over a known city looks physically sane
  (4–6 passes/day, durations 4–11 min, az sweep consistent with inclination);
  az/el cross-checked against Skyfield; tests pass.

### M3 — FastAPI backend ✅
- Endpoints: `GET /health`, `GET /satellites`, `GET /track/{norad_id}`,
  `GET /passes`.
- JSON responses shaped for the dashboard (flat, stable field names); TLE
  cache shared with CLI; localhost-only CORS for the M4 Vite dev server.
- **Acceptance:** endpoint tests via httpx/TestClient; OpenAPI docs render.

### M4 — React/Vite dashboard ✅
- Map (Leaflet) with ground track, ground-station marker, satellite selector,
  pass table; loading/error/empty/stale states; offline-by-default demo on
  the bundled sample TLE.
- **Acceptance:** dashboard renders the track and passes from the API;
  frontend tests + production build pass. (Screenshots for the README land
  in M6.)

### M5 — Validation and error analysis ✅
- Reproducible validation vs Skyfield: sub-point agreement, TLE-age chain
  stress test (labeled as such, not an accuracy claim), pass events across
  4 stations × 2 masks; committed `VALIDATION_REPORT.md` +
  `data/validation/validation_summary.json`; thresholds pinned in
  `sattrack/validate.py`; optional `--live` qualitative spot-check
  (Heavens-Above/N2YO comparison guidance, no paid APIs).
- **Acceptance:** validation artifact with reproducible methodology and an
  explicit "what this validates / what it does not" scope statement.

### M6 — Portfolio polish ✅
- README rewritten as a recruiter-facing document: overview, Mermaid
  architecture diagram (render-verified), exact commands (all re-run
  verbatim), dashboard workflow with a real captured screenshot
  (`docs/screenshots/dashboard-overview.png`), validation summary table,
  limitations, and an Engineering Relevance section; resume bullets and
  talking points in `PORTFOLIO_NOTES.md`; repo hygiene sweep.
- **Acceptance:** repo presentable to a recruiter without further explanation.

## Status

- 2026-07-04: M0 and M1 complete — 22 tests passing (incl. 5 Skyfield
  cross-validation cases); CLI verified offline against the bundled sample TLE
  and live against CelesTrak (group `stations`, ISS tracked with a 3-day-old
  epoch).
- 2026-07-04: M2 complete — `passes` CLI with SEZ look angles and
  AOS/TCA/LOS search; 41 tests passing offline (pass events cross-validated
  against Skyfield `find_events` to 5 s / 10 s / 0.3°). Deterministic check:
  6 ISS passes in 24 h from the sample-TLE epoch over 40.0N −83.0E at a 10°
  mask.
- 2026-07-04: M3 complete — FastAPI backend (`sattrack/api.py`) wrapping the
  existing library with zero duplicated math; 58 tests passing offline
  (17 new TestClient tests compare responses for equality with direct
  library calls). Satellite selection and ISO-time parsing refactored into
  shared library helpers used by both CLI and API.
- 2026-07-04: M4 complete — `dashboard/` (React 19 + Vite + TypeScript,
  react-leaflet on Carto dark tiles): satellite selector, station inputs,
  time/track/pass controls, antimeridian-safe ground track, station marker,
  pass table, loading/error/empty/stale states. 16 vitest tests + clean
  `npm run build`; backend suite still 58/58 (no API changes). Live smoke
  verified the deterministic 2019 scenario end-to-end (6 passes, values
  identical to CLI/API).
- 2026-07-04: M5 complete — `sattrack/validate.py` + committed
  `VALIDATION_REPORT.md` and JSON summary, regenerated byte-for-byte offline.
  Measured: ≤ 0.083 km sub-point separation vs Skyfield (24 h + age stress to
  +30 d), 8/8 pass-count matches, event timing ≤ 0.27 s, max-el ≤ 0.006°.
  65 backend tests passing.
- 2026-07-04: M6 complete — README/portfolio polish, no behavior changes.
  Final verification: 65 pytest + 16 vitest green, production build clean,
  validation artifacts regenerate with zero diff, every README command
  re-run verbatim (1 satellite / 91 track points / 6 passes on the
  deterministic demo), Mermaid diagram render-checked. **All milestones
  M0–M6 complete.**
