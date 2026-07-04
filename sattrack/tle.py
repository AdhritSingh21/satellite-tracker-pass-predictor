"""TLE ingestion: fetch from CelesTrak, cache locally, parse and validate.

TLE format reference: https://celestrak.org/NORAD/documentation/tle-fmt.php
Column indices below are 0-based Python slices of the 69-character lines.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

CELESTRAK_GP_URL = "https://celestrak.org/NORAD/elements/gp.php"
DEFAULT_CACHE_DIR = Path(__file__).resolve().parent.parent / "data" / "cache"
DEFAULT_MAX_AGE_HOURS = 6.0
TLE_LINE_LENGTH = 69


class TLEError(ValueError):
    """A TLE line failed structural or checksum validation."""


class SatelliteLookupError(ValueError):
    """Satellite selection failed. `kind` is one of "no_selector",
    "not_found", "ambiguous"; `candidates` lists the satellites to choose from."""

    def __init__(self, message: str, *, kind: str, candidates: list["TLE"]):
        super().__init__(message)
        self.kind = kind
        self.candidates = candidates


@dataclass(frozen=True)
class TLE:
    """One parsed two-line element set plus its verbatim source lines.

    The verbatim lines are kept because SGP4 must be initialized from the
    exact strings; the parsed fields are for display, selection and filtering.
    """

    name: str
    line1: str
    line2: str
    norad_id: int
    intl_designator: str
    epoch: datetime
    inclination_deg: float
    raan_deg: float
    eccentricity: float
    arg_perigee_deg: float
    mean_anomaly_deg: float
    mean_motion_rev_per_day: float

    @property
    def period_minutes(self) -> float:
        return 1440.0 / self.mean_motion_rev_per_day

    def age_days(self, when: datetime | None = None) -> float:
        when = when or datetime.now(timezone.utc)
        return (when - self.epoch).total_seconds() / 86400.0


def tle_checksum(line: str) -> int:
    """Modulo-10 checksum of a TLE line body: digits count as themselves,
    minus signs count as 1, everything else as 0."""
    body = line[:TLE_LINE_LENGTH - 1]
    return (sum(int(c) for c in body if c.isdigit()) + body.count("-")) % 10


def _validate_line(line: str, expected_number: int) -> None:
    if len(line) < TLE_LINE_LENGTH:
        raise TLEError(f"line {expected_number} is {len(line)} chars, expected {TLE_LINE_LENGTH}: {line!r}")
    if line[0] != str(expected_number):
        raise TLEError(f"expected line number {expected_number}, got {line[0]!r}: {line!r}")
    expected = tle_checksum(line)
    actual = line[TLE_LINE_LENGTH - 1]
    if not actual.isdigit() or int(actual) != expected:
        raise TLEError(f"checksum mismatch on line {expected_number}: expected {expected}, got {actual!r}")


def _parse_epoch(field: str) -> datetime:
    """Epoch field YYDDD.DDDDDDDD -> aware UTC datetime.

    Two-digit year convention (NORAD): 57-99 => 1957-1999, 00-56 => 2000-2056.
    """
    yy = int(field[:2])
    year = 1900 + yy if yy >= 57 else 2000 + yy
    day_of_year = float(field[2:])
    return datetime(year, 1, 1, tzinfo=timezone.utc) + timedelta(days=day_of_year - 1.0)


def parse_tle(name: str, line1: str, line2: str) -> TLE:
    """Parse and validate one element set."""
    line1, line2 = line1.rstrip("\r\n"), line2.rstrip("\r\n")
    _validate_line(line1, 1)
    _validate_line(line2, 2)

    norad1 = int(line1[2:7])
    norad2 = int(line2[2:7])
    if norad1 != norad2:
        raise TLEError(f"NORAD ID mismatch between lines: {norad1} vs {norad2}")

    return TLE(
        name=name.strip() or f"NORAD {norad1}",
        line1=line1,
        line2=line2,
        norad_id=norad1,
        intl_designator=line1[9:17].strip(),
        epoch=_parse_epoch(line1[18:32].strip()),
        inclination_deg=float(line2[8:16]),
        raan_deg=float(line2[17:25]),
        eccentricity=float("0." + line2[26:33].strip()),
        arg_perigee_deg=float(line2[34:42]),
        mean_anomaly_deg=float(line2[43:51]),
        mean_motion_rev_per_day=float(line2[52:63]),
    )


def parse_tle_text(text: str) -> list[TLE]:
    """Parse a TLE file body: 3-line sets (name + 2 lines) or bare 2-line sets."""
    lines = [ln.rstrip() for ln in text.splitlines() if ln.strip()]
    sats: list[TLE] = []
    i = 0
    while i < len(lines):
        if lines[i].startswith("1 ") and i + 1 < len(lines) and lines[i + 1].startswith("2 "):
            sats.append(parse_tle("", lines[i], lines[i + 1]))
            i += 2
        elif i + 2 < len(lines) and lines[i + 1].startswith("1 ") and lines[i + 2].startswith("2 "):
            sats.append(parse_tle(lines[i], lines[i + 1], lines[i + 2]))
            i += 3
        else:
            raise TLEError(f"unexpected line at position {i}: {lines[i]!r}")
    return sats


def load_tles(path: str | Path) -> list[TLE]:
    return parse_tle_text(Path(path).read_text(encoding="ascii"))


def select_satellite(
    sats: list[TLE],
    name: str | None = None,
    norad_id: int | None = None,
) -> TLE:
    """Pick exactly one satellite by NORAD ID or case-insensitive name substring.

    With no selector, succeeds only if `sats` has exactly one entry.
    Raises SatelliteLookupError otherwise (see its `kind` attribute).
    """
    if norad_id is not None:
        matches = [s for s in sats if s.norad_id == norad_id]
    elif name is not None:
        matches = [s for s in sats if name.lower() in s.name.lower()]
    elif len(sats) == 1:
        return sats[0]
    else:
        raise SatelliteLookupError(
            "multiple satellites available; select one by name or NORAD ID",
            kind="no_selector", candidates=sats,
        )

    if not matches:
        raise SatelliteLookupError("no satellite matched", kind="not_found", candidates=sats)
    if len(matches) > 1:
        raise SatelliteLookupError("selection is ambiguous", kind="ambiguous", candidates=matches)
    return matches[0]


def fetch_group(
    group: str = "stations",
    cache_dir: str | Path | None = None,
    max_age_hours: float = DEFAULT_MAX_AGE_HOURS,
    force: bool = False,
) -> Path:
    """Download a CelesTrak GP group as TLEs into the local cache.

    Returns the cached file path. A fresh-enough cache file short-circuits the
    network call so repeated CLI runs don't hammer CelesTrak.
    """
    cache_dir = Path(cache_dir) if cache_dir else DEFAULT_CACHE_DIR
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / f"{group}.tle"

    if not force and path.exists():
        age_hours = (time.time() - path.stat().st_mtime) / 3600.0
        if age_hours < max_age_hours:
            return path

    resp = requests.get(
        CELESTRAK_GP_URL,
        params={"GROUP": group, "FORMAT": "tle"},
        timeout=30,
    )
    resp.raise_for_status()
    sats = parse_tle_text(resp.text)  # validate before poisoning the cache
    if not sats:
        raise TLEError(f"CelesTrak returned no TLEs for group {group!r}")
    path.write_text(resp.text, encoding="ascii", newline="\n")
    return path
