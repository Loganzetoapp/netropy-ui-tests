"""The selector ratchet: test files may lose selectors, never gain them."""
import inspect

import pytest
from playwright.sync_api import Locator, Page

from scripts.selector_ratchet import REPO_ROOT, compare, count_selectors, count_tree, read_reference


@pytest.mark.parametrize("line, n", [
    ('page.get_by_role("button", name="Save").click()', 1),
    ('row.locator("td").first.get_by_text("x")', 2),
    ('page.click("#save")', 1),
    ('page.fill("#ip", "10.0.0.1")', 1),
    ('field.fill("10.0.0.1"); field.click(); field.press("Tab")', 0),
    ('metrics.check("loss", expected=0, measured=1)', 0),
    ('# page.locator("x")', 0),
    ('page.click(selector="#save")', 1),
    ('page.fill("#ip", value="10.0.0.1")', 1),
    ('page.select_option("#prefix", label="/29")', 1),
    ('field.select_option(label="/29"); field.press(key="Tab"); field.is_enabled(timeout=5)', 0),
])
def test_what_counts_as_a_selector(line, n):
    assert count_selectors(line) == n


def _arguments(method):
    """What a call has to pass: the required parameters, and select_option's value."""
    params = [p for p in inspect.signature(method).parameters.values() if p.name != "self"]
    return [p.name for p in params if p.default is p.empty or (method.__name__, p.name) == ("select_option", "value")]


def test_every_playwright_shortcut_counts_on_a_page_and_not_on_a_locator():
    """From Playwright's own signatures, so a new shortcut in an upgrade fails here."""
    shortcuts = {name: _arguments(method) for name, method in inspect.getmembers(Page, inspect.isfunction)
                 if not name.startswith("_") and _arguments(method)[:1] in (["selector"], ["source"])}
    assert len(shortcuts) > 25 and shortcuts.pop("check")   # check: RunMetrics.check has the same name
    missed = [name for name, args in shortcuts.items()
              if count_selectors(f"page.{name}({', '.join(repr(a) for a in args)})") != 1]
    assert missed == []
    on_a_locator = {name: _arguments(getattr(Locator, name)) for name in shortcuts
                    if hasattr(Locator, name) and name not in ("locator", "frame_locator")}
    assert [name for name, args in on_a_locator.items()
            if count_selectors(f"field.{name}({', '.join(repr(a) for a in args)})")] == []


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
