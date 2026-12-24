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


# --- gate: what the wan_page fixture asks after login/notice (PR A review) ---
from libraries.wan_license import gate  # noqa: E402


def _never():
    raise AssertionError("checked the emulator before its license date")


def test_gate_before_expiry_never_checks_the_emulator():
    assert gate(EXP, date(2027, 1, 1), _never) is None


def test_gate_without_a_date_never_checks_the_emulator():
    assert gate(None, date(2030, 1, 1), _never) is None


def test_gate_after_expiry_with_notice_skips():
    r = gate(EXP, EXP, lambda: True)
    assert "2027-01-02" in r and "license" in r.lower()


def test_gate_after_expiry_without_notice_runs():
    assert gate(EXP, date(2027, 2, 1), lambda: False) is None


def test_gate_after_expiry_a_failing_check_skips_with_the_error():
    def lapsed():
        raise TimeoutError("Page.goto: Timeout 30000ms exceeded.\nCall log: ...")

    r = gate(EXP, EXP, lapsed)
    assert "2027-01-02" in r and "TimeoutError" in r and "Page.goto: Timeout 30000ms exceeded." in r
    assert "Call log" not in r
