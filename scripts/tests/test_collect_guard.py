"""The collect guard: every test ID in scripts/reference/nodeids.txt is
still collected, no new one appears unrecorded, and no test file fails
to import (Review Focus 4: an import error must not pass as "fewer IDs")."""
from scripts.collect_guard import NEW, compare, parse_collect_output

REF = ["tests/a.py::test_1", "tests/a.py::test_2"]


def test_a_collection_error_is_reported_even_when_the_ids_match():
    assert compare(REF, REF, ["tests/b.py"]) == ["collection error: tests/b.py"]


def test_missing_and_new_ids_are_reported():
    got = ["tests/a.py::test_1", "tests/c.py::test_3"]
    assert compare(REF, got, []) == [
        "missing: tests/a.py::test_2",
        f"{NEW}tests/c.py::test_3",
    ]
    assert NEW == "new (add to scripts/reference/nodeids.txt in the same commit): "


def test_matching_lists_are_fine():
    assert compare(REF, list(reversed(REF)), []) == []


def test_ids_and_import_errors_are_read_from_collect_output():
    out = (
        "tests/a.py::test_1\n"
        "tests/a.py::test_2[chromium]\n"
        "==================================== ERRORS ====================================\n"
        "_________________ ERROR collecting tests/t1_auth/test_zz_copy.py _________________\n"
        "ImportError while importing test module '/repo/tests/t1_auth/test_zz_copy.py'.\n"
        "E   ModuleNotFoundError: No module named 'nonexistent_xyz'\n"
        "=========================== short test summary info ============================\n"
        "ERROR tests/t1_auth/test_zz_copy.py\n"
        "2 tests collected, 1 error in 0.15s\n"
    )
    assert parse_collect_output(out) == (
        ["tests/a.py::test_1", "tests/a.py::test_2[chromium]"],
        ["tests/t1_auth/test_zz_copy.py"],
    )
