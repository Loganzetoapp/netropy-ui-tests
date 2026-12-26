"""Columns of the Statistics page's Port and Stream tables (NTG 5.0.35).

5.0.35's saved-run Statistics page has no summary cards: its numbers are in
two tables whose headers have two rows, the groups ("Totals", "Tx Rate",
"Latency", ...) and, under each, its columns ("Avg µs", "Min µs", ...). The
"Columns ▾" menu can hide any column, so a column is found from the headers,
never by a fixed index.

Pure: RunPage reads each header cell's text, colspan and rowspan from the
page and passes them in.
"""
import re
from typing import List, Optional, Sequence, Tuple

# (text, colspan, rowspan) of one header cell, as the page has it.
Header = Tuple[str, int, int]

_TO_US = {"µs": 1.0, "us": 1.0, "ms": 1000.0}
_NUMBER = re.compile(r"\s*([\d,]+)(?:\.(\d+))?\s*")


def _clean(text: str) -> str:
    """A header's text without its sort arrows, which also separate the
    label from the unit: "Avg ▲ ▼ µs" and "Avg▲▼µs" -> "Avg µs"."""
    return re.sub(r"\s+", " ", re.sub("[▲▼]", " ", text)).strip()


def _grid(rows: Sequence[Sequence[Header]]) -> List[List[Optional[str]]]:
    """Each header row as one entry per table column, spans filled in."""
    grid: List[List[Optional[str]]] = [[] for _ in rows]
    for r, row in enumerate(rows):
        c = 0
        for text, colspan, rowspan in row:
            while c < len(grid[r]) and grid[r][c] is not None:
                c += 1  # a cell from a row above spans down into this one
            for line in grid[r:r + max(rowspan, 1)]:
                line.extend([None] * (c + colspan - len(line)))
                line[c:c + colspan] = [_clean(text)] * colspan
            c += colspan
    return grid


def stat_column(rows: Sequence[Sequence[Header]], group: str, stat: str) -> Tuple[int, str]:
    """The column index of `stat` ("Avg", "Max", "Tx Rate") under `group`
    ("Latency", "Current (Last 1 s)", ...), and the unit its header shows."""
    grid = _grid(rows)
    wanted = stat.split(" ")
    top, sub = grid[0], grid[-1]
    for c, name in enumerate(top):
        words = (sub[c] or "").split(" ") if c < len(sub) else []
        if name == group and words[:len(wanted)] == wanted:
            return c, words[-1]
    groups = ", ".join(dict.fromkeys(n for n in top if n))
    columns = ", ".join(sub[c] or "?" for c, name in enumerate(top) if name == group and c < len(sub))
    raise LookupError(f"no {stat!r} column under {group!r} in the table "
                      f"(groups: {groups}; {group} columns: {columns or 'none'})")


def parse_stat(text: str, unit: str) -> Tuple[float, float]:
    """A latency or jitter cell ("21.401", "1,234.5") in `unit` ("µs" or
    "ms") as (value in µs, the display's resolution in µs)."""
    if unit not in _TO_US:
        raise ValueError(f"unknown unit {unit!r} (expected one of {', '.join(_TO_US)})")
    m = _NUMBER.fullmatch(text)
    if not m:
        raise ValueError(f"not a number: {text!r}")
    whole, decimals = m.group(1).replace(",", ""), m.group(2) or ""
    scale = _TO_US[unit]
    value = float(f"{whole}.{decimals}" if decimals else whole) * scale
    return value, 10 ** -len(decimals) * scale


def cell_at(cells: Sequence[Tuple[str, int]], col: int) -> str:
    """The text of the cell covering table column `col` in one body row,
    given each cell's (text, colspan) in order (header cells included)."""
    start = 0
    for text, colspan in cells:
        if start <= col < start + max(colspan, 1):
            return text
        start += max(colspan, 1)
    raise LookupError(f"no column {col} in a row of {start} columns")
