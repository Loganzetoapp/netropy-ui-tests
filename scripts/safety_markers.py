"""The safety marker rule (CLAUDE.md "Markers"): every test is exactly one
of `hardware_free` (no traffic, safe anytime) or `stateful` (real traffic
on shared lab hardware), and a bare `pytest` runs only the first kind.

Pure: the root conftest's hooks pass in what pytest collected and chose.
"""
from typing import Iterable, List, Optional, Set, Tuple

SAFETY_MARKERS = ("hardware_free", "stateful")
# pytest.ini's default -m; a -m on the command line replaces it.
DEFAULT_MARKEXPR = "hardware_free and not quarantine"
DEFAULT_HINT = ("Only hardware-free tests run by default. To run a traffic test, "
                "add -m stateful (and check the box is free first).")


def problems(tests: Iterable[Tuple[str, Set[str]]]) -> List[str]:
    """One line per test (nodeid, its marker names) that doesn't carry
    exactly one safety marker."""
    lines = []
    for nodeid, markers in tests:
        has = sorted(set(markers) & set(SAFETY_MARKERS))
        if len(has) != 1:
            lines.append(f"{nodeid}: needs exactly one of hardware_free / stateful "
                         f"(has: {', '.join(has) or 'none'})")
    return lines


def default_marker_hint(markexpr: str, selected: int, deselected_stateful: int) -> Optional[str]:
    """What to tell someone whose plain `pytest <stateful test>` ran
    nothing: only under the default -m, with nothing selected, and when
    stateful tests were left out."""
    if markexpr == DEFAULT_MARKEXPR and selected == 0 and deselected_stateful > 0:
        return DEFAULT_HINT
    return None
