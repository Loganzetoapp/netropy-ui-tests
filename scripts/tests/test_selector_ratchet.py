"""The selector ratchet: test files may lose selectors, never gain them."""
import pytest

from scripts.selector_ratchet import REPO_ROOT, compare, count_selectors, count_tree, read_reference


@pytest.mark.parametrize("line, n", [
    ('page.get_by_role("button", name="Save").click()', 1),
    ('row.locator("td").first.get_by_text("x")', 2),
    ('page.click("#save")', 1),
    ('page.fill("#ip", "10.0.0.1")', 1),
    ('field.fill("10.0.0.1"); field.click(); field.press("Tab")', 0),
    ('metrics.check("loss", expected=0, measured=1)', 0),
    ('# page.locator("x")', 0),
])
def test_what_counts_as_a_selector(line, n):
    assert count_selectors(line) == n


def test_a_count_may_only_go_down():
    ref = {"tests/a.py": 3, "tests/b.py": 2, "tests/gone.py": 1}
    assert compare(ref, ref) == []
    assert compare(ref, {"tests/a.py": 4, "tests/b.py": 1, "tests/new.py": 1}) == [
        "tests/a.py: 4 selectors, 3 allowed. Put the new one in libraries/ (CLAUDE.md, Shared library).",
        "tests/b.py: down to 1, lower its line in scripts/reference/selector-counts.txt to match.",
        "tests/gone.py: down to 0, remove its line from scripts/reference/selector-counts.txt.",
        "tests/new.py: 1 selectors, 0 allowed. Put the new one in libraries/ (CLAUDE.md, Shared library).",
    ]


def test_the_reference_matches_the_tests_today():
    assert compare(read_reference(), count_tree(REPO_ROOT / "tests")) == []
