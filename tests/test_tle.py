"""TLE parsing and validation tests (offline, against the bundled sample file)."""

from datetime import date, timezone

import pytest

from sattrack.tle import TLE, TLEError, parse_tle, parse_tle_text, tle_checksum

ISS_L1 = "1 25544U 98067A   19343.69339541  .00001764  00000-0  40967-4 0  9998"
ISS_L2 = "2 25544  51.6439 211.2001 0007417  17.6667  85.6398 15.50103472202482"


def _with_fixed_checksum(line: str) -> str:
    """Recompute the checksum digit for a synthetic/edited TLE line."""
    return line[:68] + str(tle_checksum(line))


class TestParsing:
    def test_sample_file_loads(self, sample_sats):
        assert len(sample_sats) == 1

    def test_iss_fields(self, iss: TLE):
        assert iss.name == "ISS (ZARYA)"
        assert iss.norad_id == 25544
        assert iss.intl_designator == "98067A"
        assert iss.inclination_deg == pytest.approx(51.6439)
        assert iss.raan_deg == pytest.approx(211.2001)
        assert iss.eccentricity == pytest.approx(0.0007417)
        assert iss.arg_perigee_deg == pytest.approx(17.6667)
        assert iss.mean_anomaly_deg == pytest.approx(85.6398)
        assert iss.mean_motion_rev_per_day == pytest.approx(15.50103472)
        # ~92.9 minute LEO period
        assert 90.0 < iss.period_minutes < 94.0

    def test_epoch_parsing(self, iss: TLE):
        # day 343.69339541 of 2019 = Dec 9, 16:38:29 UTC
        assert iss.epoch.tzinfo == timezone.utc
        assert iss.epoch.date() == date(2019, 12, 9)
        assert iss.epoch.hour == 16
        assert iss.epoch.minute == 38

    def test_two_digit_year_windowing(self):
        # 57 => 1957 (Sputnik era), 20 => 2020
        old = _with_fixed_checksum("1 00001U 57001A   57001.00000000  .00000000  00000-0  00000-0 0  0000")
        l2 = _with_fixed_checksum("2 00001  65.0000   0.0000 0000000   0.0000   0.0000 15.00000000    10")
        assert parse_tle("SPUTNIK-ERA", old, l2).epoch.year == 1957

    def test_bare_two_line_sets_get_fallback_name(self):
        sats = parse_tle_text(ISS_L1 + "\n" + ISS_L2 + "\n")
        assert sats[0].name == "NORAD 25544"


class TestValidation:
    def test_checksum_values(self):
        assert tle_checksum(ISS_L1) == 8
        assert tle_checksum(ISS_L2) == 2

    def test_corrupted_digit_rejected(self):
        bad = ISS_L1.replace("19343", "19344")  # bit-rot without fixing checksum
        with pytest.raises(TLEError, match="checksum"):
            parse_tle("ISS", bad, ISS_L2)

    def test_swapped_lines_rejected(self):
        with pytest.raises(TLEError, match="line number"):
            parse_tle("ISS", ISS_L2, ISS_L1)

    def test_truncated_line_rejected(self):
        with pytest.raises(TLEError, match="chars"):
            parse_tle("ISS", ISS_L1[:60], ISS_L2)

    def test_norad_mismatch_rejected(self):
        other = _with_fixed_checksum("2 25545  51.6439 211.2001 0007417  17.6667  85.6398 15.50103472202482")
        with pytest.raises(TLEError, match="mismatch"):
            parse_tle("ISS", ISS_L1, other)

    def test_garbage_text_rejected(self):
        with pytest.raises(TLEError):
            parse_tle_text("this is not\na TLE file\nat all")
