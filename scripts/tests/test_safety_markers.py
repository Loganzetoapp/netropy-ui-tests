"""Every test is exactly one of hardware_free / stateful, and a bare
`pytest` that selects nothing because the tests asked for are stateful
says how to run them."""
from scripts.safety_markers import DEFAULT_MARKEXPR, default_marker_hint, problems


def test_one_marker_each_is_fine():
    assert problems([("a.py::t1", {"hardware_free"}), ("a.py::t2", {"stateful", "smoke"})]) == []


def test_a_test_with_no_safety_marker():
    assert problems([("a.py::t3", {"smoke"})]) == [
        "a.py::t3: needs exactly one of hardware_free / stateful (has: none)"
    ]


def test_a_test_with_both():
    assert problems([("a.py::t4", {"stateful", "hardware_free"})]) == [
        "a.py::t4: needs exactly one of hardware_free / stateful (has: hardware_free, stateful)"
    ]


def test_the_hint_shows_when_the_default_selects_nothing_but_stateful_tests():
    hint = default_marker_hint(DEFAULT_MARKEXPR, selected=0, deselected_stateful=3)
    assert hint == ("Only hardware-free tests run by default. To run a traffic test, "
                    "add -m stateful (and check the box is free first).")


def test_no_hint_otherwise():
    assert default_marker_hint(DEFAULT_MARKEXPR, selected=2, deselected_stateful=3) is None
    assert default_marker_hint(DEFAULT_MARKEXPR, selected=0, deselected_stateful=0) is None
    assert default_marker_hint("stateful", selected=0, deselected_stateful=3) is None


def test_the_default_expression():
    assert DEFAULT_MARKEXPR == "hardware_free and not quarantine"
