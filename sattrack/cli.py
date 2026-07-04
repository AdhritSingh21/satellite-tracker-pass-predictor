"""Command-line interface: fetch TLEs, list satellites, print ground tracks."""

from __future__ import annotations

import argparse
import csv
import sys
from datetime import datetime, timezone
from pathlib import Path

from sattrack import __version__
from sattrack.passes import DEFAULT_MIN_ELEVATION_DEG, DEFAULT_STEP_SECONDS, GroundStation, predict_passes
from sattrack.propagate import PropagationError, ground_track, parse_utc
from sattrack.tle import (
    DEFAULT_MAX_AGE_HOURS,
    SatelliteLookupError,
    TLE,
    TLEError,
    fetch_group,
    load_tles,
    select_satellite,
)

STALE_TLE_WARN_DAYS = 7.0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="sattrack",
        description="Fetch public TLEs, propagate satellites with SGP4, print ground tracks.",
    )
    p.add_argument("--version", action="version", version=f"sattrack {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    f = sub.add_parser("fetch", help="download a CelesTrak TLE group into the local cache")
    f.add_argument("--group", default="stations", help="CelesTrak group name (default: stations)")
    f.add_argument("--cache-dir", type=Path, default=None, help="cache directory (default: data/cache)")
    f.add_argument("--max-age-hours", type=float, default=DEFAULT_MAX_AGE_HOURS,
                   help="reuse cached file younger than this (default: %(default)s)")
    f.add_argument("--force", action="store_true", help="re-download even if cache is fresh")

    l = sub.add_parser("list", help="list satellites in a TLE file")
    l.add_argument("--tle", type=Path, required=True, help="path to a TLE file")

    t = sub.add_parser("track", help="print timestamped sub-satellite lat/lon/alt points")
    t.add_argument("--tle", type=Path, required=True, help="path to a TLE file")
    sel = t.add_mutually_exclusive_group()
    sel.add_argument("--sat", help="satellite name (case-insensitive substring match)")
    sel.add_argument("--norad", type=int, help="NORAD catalog number")
    t.add_argument("--start", help="UTC start time, ISO format (default: now)")
    t.add_argument("--duration", type=float, default=90.0, help="minutes to propagate (default: %(default)s)")
    t.add_argument("--step", type=float, default=60.0, help="seconds between points (default: %(default)s)")
    t.add_argument("--csv", type=Path, help="also write the track to this CSV file")

    pa = sub.add_parser("passes", help="predict passes over a ground station")
    pa.add_argument("--tle", type=Path, required=True, help="path to a TLE file")
    psel = pa.add_mutually_exclusive_group()
    psel.add_argument("--sat", help="satellite name (case-insensitive substring match)")
    psel.add_argument("--norad", type=int, help="NORAD catalog number")
    pa.add_argument("--lat", type=float, required=True, help="station geodetic latitude, deg N")
    pa.add_argument("--lon", type=float, required=True, help="station longitude, deg E")
    pa.add_argument("--alt", type=float, default=0.0, help="station altitude, metres (default: 0)")
    pa.add_argument("--start", help="UTC start time, ISO format (default: now)")
    pa.add_argument("--hours", type=float, default=24.0, help="search window length (default: %(default)s)")
    pa.add_argument("--min-elevation", type=float, default=DEFAULT_MIN_ELEVATION_DEG, dest="min_elevation",
                    help="elevation mask in degrees; 0 = horizon-to-horizon (default: %(default)s)")
    pa.add_argument("--step", type=float, default=DEFAULT_STEP_SECONDS,
                    help="coarse scan step in seconds (default: %(default)s)")
    return p


def _select_satellite(sats: list[TLE], name: str | None, norad: int | None) -> TLE:
    try:
        return select_satellite(sats, name=name, norad_id=norad)
    except SatelliteLookupError as exc:
        listing = "\n".join(f"  {s.norad_id:>6}  {s.name}" for s in exc.candidates)
        header = {
            "no_selector": "File contains multiple satellites; pick one with --sat or --norad:",
            "not_found": "No satellite matched. Available:",
            "ambiguous": "Ambiguous selection, matched:",
        }[exc.kind]
        raise SystemExit(f"{header}\n{listing}")


def _parse_start(value: str | None) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    try:
        return parse_utc(value)
    except ValueError as exc:
        raise SystemExit(f"Could not parse --start {value!r}: {exc}")


def cmd_fetch(args: argparse.Namespace) -> int:
    path = fetch_group(args.group, cache_dir=args.cache_dir,
                       max_age_hours=args.max_age_hours, force=args.force)
    sats = load_tles(path)
    print(f"{len(sats)} TLEs for group '{args.group}' at {path}")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    sats = load_tles(args.tle)
    print(f"{'NORAD':>6}  {'NAME':<24} {'EPOCH (UTC)':<20} {'INC deg':>8} {'ECC':>9} {'PERIOD min':>10}")
    for s in sats:
        print(f"{s.norad_id:>6}  {s.name:<24} {s.epoch:%Y-%m-%d %H:%M:%S}  {s.inclination_deg:>8.4f} "
              f"{s.eccentricity:>9.7f} {s.period_minutes:>10.2f}")
    return 0


def _warn_if_stale(sat: TLE, start) -> None:
    age = sat.age_days(start)
    if abs(age) > STALE_TLE_WARN_DAYS:
        print(f"WARNING: TLE epoch is {age:+.1f} days from start time; SGP4 accuracy degrades "
              f"with TLE age. Run 'sattrack fetch' for fresh elements.", file=sys.stderr)


def cmd_track(args: argparse.Namespace) -> int:
    sats = load_tles(args.tle)
    sat = _select_satellite(sats, args.sat, args.norad)
    start = _parse_start(args.start)
    _warn_if_stale(sat, start)

    points = ground_track(sat, start, duration_minutes=args.duration, step_seconds=args.step)

    print(f"# {sat.name} (NORAD {sat.norad_id}), epoch {sat.epoch:%Y-%m-%d %H:%M:%S} UTC")
    print(f"{'TIME (UTC)':<20} {'LAT deg':>9} {'LON deg':>10} {'ALT km':>9}")
    for pt in points:
        print(f"{pt.time:%Y-%m-%d %H:%M:%S} {pt.latitude_deg:>9.4f} {pt.longitude_deg:>10.4f} "
              f"{pt.altitude_km:>9.2f}")

    if args.csv:
        args.csv.parent.mkdir(parents=True, exist_ok=True)
        with open(args.csv, "w", newline="", encoding="ascii") as fh:
            writer = csv.writer(fh)
            writer.writerow(["time_utc", "latitude_deg", "longitude_deg", "altitude_km"])
            for pt in points:
                writer.writerow([pt.time.isoformat(), f"{pt.latitude_deg:.6f}",
                                 f"{pt.longitude_deg:.6f}", f"{pt.altitude_km:.3f}"])
        print(f"Wrote {len(points)} points to {args.csv}", file=sys.stderr)
    return 0


def cmd_passes(args: argparse.Namespace) -> int:
    sats = load_tles(args.tle)
    sat = _select_satellite(sats, args.sat, args.norad)
    start = _parse_start(args.start)
    _warn_if_stale(sat, start)

    try:
        station = GroundStation(latitude_deg=args.lat, longitude_deg=args.lon, altitude_m=args.alt)
    except ValueError as exc:
        raise SystemExit(f"error: {exc}")

    passes = predict_passes(sat, station, start, hours=args.hours,
                            min_elevation_deg=args.min_elevation, step_seconds=args.step)

    print(f"# {sat.name} (NORAD {sat.norad_id}) over "
          f"{station.latitude_deg:.4f}N {station.longitude_deg:.4f}E alt {station.altitude_m:.0f} m")
    print(f"# window {start:%Y-%m-%d %H:%M:%S} UTC + {args.hours:g} h, "
          f"elevation mask {args.min_elevation:g} deg")
    if not passes:
        print(f"No passes above {args.min_elevation:g} deg in this window.")
        return 0

    print(f"{'AOS (UTC)':<19} {'AZ':>6} {'TCA (UTC)':<19} {'MAX EL':>6} {'LOS (UTC)':<19} {'AZ':>6} {'DUR':>6}")
    for p in passes:
        print(f"{p.aos:%Y-%m-%d %H:%M:%S} {p.aos_azimuth_deg:>6.1f} "
              f"{p.tca:%Y-%m-%d %H:%M:%S} {p.max_elevation_deg:>6.1f} "
              f"{p.los:%Y-%m-%d %H:%M:%S} {p.los_azimuth_deg:>6.1f} {p.duration:>6}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return {"fetch": cmd_fetch, "list": cmd_list, "track": cmd_track,
                "passes": cmd_passes}[args.command](args)
    except (TLEError, PropagationError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
