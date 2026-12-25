"""The selector ratchet for `make check`: no test file may hold more
selectors than scripts/reference/selector-counts.txt says, and a file that
lost some gets its line lowered in the same commit, so the count only ever
goes down. Selectors belong in libraries/ (CLAUDE.md, Shared library): a
new NTG build should mean fixing the library, not the tests.

    python scripts/selector_ratchet.py

Reads the source, runs nothing. page.check("#id") is not counted, since
RunMetrics.check has the same name."""
import ast
import sys
from pathlib import Path
from typing import Dict, List

REPO_ROOT = Path(__file__).resolve().parent.parent
REFERENCE = REPO_ROOT / "scripts" / "reference" / "selector-counts.txt"
_REF_NAME = "scripts/reference/selector-counts.txt"

_FINDERS = {"locator", "frame_locator", "query_selector", "query_selector_all", "wait_for_selector",
            "eval_on_selector", "eval_on_selector_all", "drag_and_drop"}
# Page's shortcuts take the selector first. The same methods on a locator
# take one argument less, so the number of arguments tells them apart.
# Options (timeout=, force=, ...) don't count as arguments; these do.
_SELECTOR_IF_ARGS = {
    **dict.fromkeys(("click", "dblclick", "hover", "tap", "focus", "uncheck", "is_visible", "is_hidden",
                     "is_enabled", "is_disabled", "is_editable", "is_checked", "inner_text", "inner_html",
                     "text_content", "input_value"), 1),
    **dict.fromkeys(("fill", "press", "type", "select_option", "get_attribute", "set_checked",
                     "set_input_files", "dispatch_event"), 2),
}
_ARGUMENT_KEYWORDS = {"selector", "value", "label", "index", "element", "key", "text", "name", "checked",
                      "files", "type"}


def count_selectors(source: str) -> int:
    return sum(_is_selector(node) for node in ast.walk(ast.parse(source)))


def _is_selector(node: ast.AST) -> bool:
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
        return False
    method = node.func.attr
    if method in _FINDERS or method.startswith("get_by_"):
        return True
    given = len(node.args) + sum(k.arg in _ARGUMENT_KEYWORDS for k in node.keywords)
    return method in _SELECTOR_IF_ARGS and given >= _SELECTOR_IF_ARGS[method]


def count_tree(root: Path) -> Dict[str, int]:
    """{path from the repo root: selectors} for the test files that have any."""
    counts = {path.relative_to(REPO_ROOT).as_posix(): count_selectors(path.read_text(encoding="utf-8"))
              for path in sorted(root.rglob("*.py"))}
    return {path: n for path, n in counts.items() if n}


def read_reference() -> Dict[str, int]:
    lines = [line.split(maxsplit=1) for line in REFERENCE.read_text(encoding="utf-8").splitlines() if line.strip()]
    return {path: int(n) for n, path in lines}


def compare(reference: Dict[str, int], counts: Dict[str, int]) -> List[str]:
    """One problem line per file whose count isn't the reference's."""
    problems = []
    for path in sorted(set(reference) | set(counts)):
        allowed, n = reference.get(path, 0), counts.get(path, 0)
        if n > allowed:
            problems.append(f"{path}: {n} selectors, {allowed} allowed. "
                            "Put the new one in libraries/ (CLAUDE.md, Shared library).")
        elif n < allowed and n:
            problems.append(f"{path}: down to {n}, lower its line in {_REF_NAME} to match.")
        elif n < allowed:
            problems.append(f"{path}: down to 0, remove its line from {_REF_NAME}.")
    return problems


def main() -> int:
    counts = count_tree(REPO_ROOT / "tests")
    problems = compare(read_reference(), counts)
    if problems:
        print("selector ratchet: FAILED")
        print("\n".join(problems))
        return 1
    print(f"selector ratchet: {sum(counts.values())} selectors in {len(counts)} test files, none added")
    return 0


if __name__ == "__main__":
    sys.exit(main())
