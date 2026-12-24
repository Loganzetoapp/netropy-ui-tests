"""When WAN tests skip because the emulator's temporary license has lapsed.

Hermetic: no browser, no lab box. Run with
`pytest libraries/tests --confcutdir=libraries -o addopts="" -p no:playwright -p no:cacheprovider`.
"""
from datetime import date

from libraries.wan_license import parse_date, skip_reason

EXP = date(2027, 1, 2)


def test_before_expiry_never_skips():
    assert skip_reason(EXP, date(2027, 1, 1), notice_shown=True) is None


def test_on_expiry_day_with_notice_skips_with_reason():
    r = skip_reason(EXP, EXP, notice_shown=True)
    assert "2027-01-02" in r and "license" in r.lower()


def test_after_expiry_without_notice_runs():  # key installed
    assert skip_reason(EXP, date(2027, 2, 1), notice_shown=False) is None


def test_no_expiry_configured_never_skips():
    assert skip_reason(None, date(2030, 1, 1), notice_shown=True) is None


def test_parse_date():
    assert parse_date("2027-01-02") == EXP
    assert parse_date("") is None and parse_date(None) is None and parse_date("soon") is None
