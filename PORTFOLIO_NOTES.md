# Portfolio Notes

Resume-ready bullets and interview talking points for this project. Every
claim below is tied to committed code, tests, or the committed validation
artifacts (`VALIDATION_REPORT.md`, `data/validation/validation_summary.json`).

## Resume bullets

- Built an end-to-end satellite tracking and ground-station pass-prediction
  system in Python (SGP4/TLE): TLE ingestion from CelesTrak with checksum
  validation and local caching, hand-implemented TEME→ECEF→WGS84 and SEZ
  look-angle transforms, and AOS/TCA/LOS pass search using a coarse elevation
  scan refined by bisection and golden-section optimization.
- Cross-validated the coordinate and pass-event chain against Skyfield:
  ≤ 0.083 km sub-satellite-point separation (24 h scan plus TLE-age stress
  to +30 days) and ≤ 0.27 s pass-event timing across 8 station/mask scenarios
  (71 passes, all counts matching), with pinned thresholds and a
  byte-reproducible validation report committed to the repository.
- Shipped the stack as a reusable library, CLI, FastAPI backend, and
  React/Leaflet dashboard with 81 automated tests (65 pytest, 16 vitest)
  that run fully offline against a deterministic bundled TLE fixture.
- Documented an honest error budget — TLE aging, SGP4 analytic-model limits,
  UT1≈UTC, neglected polar motion and refraction, geometric-vs-visible pass
  conventions — explicitly separating measured claims from cited literature.

## Interview talking points

- **Why the validation is scoped the way it is.** Skyfield wraps the same
  SGP4 core, so agreement proves the frame transforms, geodesy, look-angle
  math, and event search are right — it cannot prove SGP4-vs-reality
  accuracy. The report says exactly what is measured versus cited. Being able
  to articulate that boundary is the point.
- **Geodetic vs geocentric latitude.** A test "failure" during development
  was actually correct physics: geodetic latitude of a sub-satellite point
  exceeds the orbital inclination by up to ~0.19° because of Earth's
  oblateness. The test bound was widened with a documented rationale instead
  of papering over it.
- **Numerical care in small places.** The ECEF→geodetic altitude uses the
  `p·cosφ + z·sinφ − a·W` form because the naive `p/cosφ − N` form loses
  precision near the poles (caught by a round-trip test at 89.9° latitude).
- **Why the demo is deterministic.** Tests and the default dashboard workflow
  run on a bundled 2019 ISS TLE, so results reproduce bit-for-bit on any
  machine with no network. Live CelesTrak data is a clearly separated,
  optional path — freshness is an operational concern, not a test dependency.
- **Ops-flavored details.** Stale-TLE warnings at 7 days (CLI, API, and
  dashboard banner), elevation-mask conventions, UTC everywhere, and pass
  tables formatted the way ground-segment tools actually present them.
