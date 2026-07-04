import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from sattrack.tle import TLE, load_tles  # noqa: E402

SAMPLE_TLE_PATH = REPO_ROOT / "data" / "sample_tles.txt"


@pytest.fixture(scope="session")
def sample_sats() -> list[TLE]:
    return load_tles(SAMPLE_TLE_PATH)


@pytest.fixture(scope="session")
def iss(sample_sats) -> TLE:
    return next(s for s in sample_sats if s.norad_id == 25544)
