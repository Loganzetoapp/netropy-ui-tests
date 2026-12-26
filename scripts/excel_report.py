"""Excel summary of traffic runs, optionally emailed.

    python scripts/excel_report.py                  # latest pytest session with traffic runs
    python scripts/excel_report.py --run 20261024T000029Z
    python scripts/excel_report.py --all            # every session in results/history
    python scripts/excel_report.py --email          # build, then email to REPORT_EMAIL_TO
    python scripts/excel_report.py --email --to a@example.com,b@example.com
    python scripts/excel_report.py --email --dry-run   # show the email, don't send

Sheets:
  Summary         the session(s) in sentences: what ran where, the counts, and
                  a line per traffic run saying what it did and which checks
                  did not hold (expected vs measured), failures first.
  Failures        every test that didn't pass: test failure, system failure
                  (the unit, not the test) or skip, with why and any failed checks.
  Test runs       one row per NTG run (a WAN test has a baseline and an impaired
                  run) and its ports: line rate, frame size, frames sent /
                  received, loss, delay, PASS / FAIL for each, and the NTG's
                  own verdict ("NO RULES" when the testbed had no pass/fail
                  rules, NTG 5.0.34+).
  Session Strike  connections opened / closed / failed, error %, peak and rate
                  per Session Strike run (only when there are some).

PASS / FAIL is judged by the checks the test itself recorded on its summary
sheet (run_metrics.py). A metric the test didn't check shows "—": this
script never invents a criterion. A failed check the test reports but
doesn't enforce shows "FAIL (not enforced)". The sentences come from
scripts/report_text.py.

Reads results/history/<run>.json and, for frame size, the run's
results/metrics/ sidecar (git-ignored, so it may be missing on another
clone). Writes results/excel/<run>.xlsx (git-ignored).

Email settings come from .env (see .env.example): REPORT_EMAIL_TO
(comma-separated; --to overrides it for one send) and REPORT_EMAIL_VIA:
  smtp     (default) SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASS, REPORT_EMAIL_FROM.
           Plain password login: no good for an account with multi-factor sign-in.
  outlook  Outlook for Mac sends it as the signed-in user (AppleScript), so no
           password is stored. macOS only, Outlook signed in.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import smtplib
import ssl
import subprocess
import sys
from email.message import EmailMessage
from pathlib import Path
from typing import List, Optional

from datetime import datetime

from dotenv import load_dotenv
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

try:
    from scripts import report_text as rt
except ImportError:  # run as `python scripts/excel_report.py`: scripts/ is on sys.path
    import report_text as rt

ROOT = Path(__file__).resolve().parent.parent
HISTORY_DIR = ROOT / "results" / "history"
OUT_DIR = ROOT / "results" / "excel"
LOGO = ROOT / "webapp" / "static" / "apposite-logo.png"

PASS, FAIL, NOT_CHECKED = "PASS", "FAIL", "—"

# The NTG web UI's own palette (its :root CSS variables, 5.0.16), so the
# sheet reads like the product: navy headings, slate table headers, soft
# pill badges, the cyan -> navy brand gradient.
NAVY, NAVY_DARK, CYAN, ACCENT = "0E529E", "093D78", "13C9FB", "1E9BD7"
BG, SURFACE, SURFACE_ALT, BORDER, ROW_LINE = "E3ECFA", "EEF3FC", "E9F0FB", "B9CDEB", "D2DEF3"
TEXT, TEXT_SEC, TEXT_MUTED = "111F38", "3A5686", "6A89B3"
GREEN_DARK, GREEN_LIGHT = "6D9200", "F0F8D6"
DANGER_STRONG, DANGER_BG = "B91C1C", "FEF2F2"
WARNING_DARK, WARNING_BG = "B45309", "FFFBEB"
FONT, MONO = "Arial", "Consolas"  # a sans like the UI's system font, on every machine; Office's monospace

# value -> (text colour, fill) for the pill-style cells
PILLS = {
    PASS: (GREEN_DARK, GREEN_LIGHT),
    FAIL: (DANGER_STRONG, DANGER_BG),
    "ERROR": (DANGER_STRONG, DANGER_BG),
    f"{FAIL} (not enforced)": (WARNING_DARK, WARNING_BG),
    "SKIP": (TEXT_MUTED, SURFACE_ALT),
    NOT_CHECKED: (TEXT_MUTED, SURFACE_ALT),
    "NO RULES": (TEXT_MUTED, SURFACE_ALT),
    "UNKNOWN": (WARNING_DARK, WARNING_BG),
}

COLUMNS = [
    ("Session", 18), ("Test", 46), ("Run", 14), ("Port", 9), ("Result", 9), ("NTG verdict", 11),
    ("Line rate", 12), ("TX rate (Mbps)", 13), ("RX rate (Mbps)", 13), ("Rate", 20),
    ("Frame size (B)", 13),
    ("Frames sent", 14), ("Frames received", 15), ("Frames", 20),
    ("Loss %", 9), ("Loss", 20),
    ("Avg delay (ms)", 13), ("Delay", 20),
    ("Notes", 60),
]
# Each run is an "All ports" row (the run's totals and run-level checks) and
# then one row per NTG port: that port's own figures and checks. A port's
# frames sent are what it transmitted; its frames received, loss and delay
# are for the traffic arriving at it (how the NTG reports a port).
ALL_PORTS = "All ports"
_COL = {name: i for i, (name, _) in enumerate(COLUMNS)}


# --- loading ------------------------------------------------------------
def sessions(run_id: Optional[str], every: bool) -> List[dict]:
    files = sorted(HISTORY_DIR.glob("*.json"))
    if run_id:
        path = HISTORY_DIR / f"{run_id}.json"
        if not path.exists():
            sys.exit(f"No session {run_id!r} in {HISTORY_DIR}")
        return [json.loads(path.read_text())]
    loaded = [json.loads(f.read_text()) for f in files]
    with_traffic = [s for s in loaded if any(_is_traffic(t) for t in s.get("tests", []))]
    if not with_traffic:
        sys.exit(f"No session in {HISTORY_DIR} has traffic tests")
    return with_traffic if every else with_traffic[-1:]


def _is_traffic(test: dict) -> bool:
    """A test with a summary sheet: it ran traffic, or tried to (a test that
    failed before saving a run still has one, with no runs on it)."""
    return bool(test.get("metrics"))


def _runs(test: dict) -> list:
    return ((test.get("metrics") or {}).get("runs")) or []


def _frame_sizes(test: dict, label: str) -> str:
    """Frame size(s) of the run's streams, from the metrics sidecar."""
    sidecar = test.get("metrics_file")
    if not sidecar or not (ROOT / sidecar).exists():
        return ""
    for run in json.loads((ROOT / sidecar).read_text()).get("runs", []):
        if run.get("label") == label:
            config = (run.get("series") or {}).get("ntg-config") or {}
            sizes = sorted({s.get("frame-size") for s in config.get("stream", []) if s.get("frame-size")})
            return " / ".join(str(s) for s in sizes)
    return ""


# --- judging --------------------------------------------------------------
def _checks_for(checks: list, label: str, labels: list) -> list:
    """The checks about run `label`: named "<label>: ...". Checks with no
    run prefix (a test's own extra checks) belong to the test's last run."""
    def prefix(name):
        head = name.split(":", 1)[0]
        return head if head in labels else None
    return [c for c in checks
            if prefix(c["name"]) == label or (prefix(c["name"]) is None and label == labels[-1])]


def _verdict(checks: list, pattern: str, exclude: str = None) -> str:
    matched = [c for c in checks if re.search(pattern, c["name"], re.I)
               and not (exclude and re.search(exclude, c["name"], re.I))]
    if not matched:
        return NOT_CHECKED
    if all(c["ok"] for c in matched):
        return PASS
    if any(not c["ok"] and c.get("enforced", True) for c in matched):
        return FAIL
    return f"{FAIL} (not enforced)"


def _port_checks(checks: list, port: int) -> dict:
    """The checks about one NTG port, by what they judge. Check names say
    the port ("NTG Port 1 avg TX ...") or the direction ("udp-1500 1→2 ...",
    "3→4 emulator frames delivered ..."): sending is the from-port's,
    receiving, loss and delay are the to-port's."""
    sends = re.compile(rf"(?<!\d){port}→\d+")
    gets = re.compile(rf"\d+→{port}(?!\d)")
    def pick(pattern, side, exclude=None):
        return [c for c in checks if side.search(c["name"]) and re.search(pattern, c["name"], re.I)
                and not (exclude and re.search(exclude, c["name"], re.I))]
    own = re.compile(rf"\bPort {port}\b")
    return {
        "rate": [c for c in checks if own.search(c["name"]) and "avg TX" in c["name"]],
        "frames": pick(r"frames sent", sends)
                  + pick(r"frames received|frames delivered = NTG frames received", gets),
        "loss": pick(r"loss %|frames lost", gets, exclude=r"drop rate"),
        "delay": pick(r"latency", gets, exclude=r"Avg Latency card"),
    }


def _judge(matched: list) -> str:
    """PASS / FAIL / FAIL (not enforced) / — for a set of checks."""
    if not matched:
        return NOT_CHECKED
    if all(c["ok"] for c in matched):
        return PASS
    if any(not c["ok"] and c.get("enforced", True) for c in matched):
        return FAIL
    return f"{FAIL} (not enforced)"


def _port_result(verdicts: list) -> str:
    """A port row's Result: FAIL if any of its checks failed, PASS if it had
    checks and all passed, — if nothing was checked on that port."""
    if any(v == FAIL for v in verdicts):
        return FAIL
    if any(v.startswith(PASS) or v.startswith(FAIL) for v in verdicts):
        return PASS if all(v in (PASS, NOT_CHECKED) for v in verdicts) else f"{FAIL} (not enforced)"
    return NOT_CHECKED


def _ms(us):
    return round(us / 1000, 3) if us is not None else None  # saved in µs


def _fmt_rate(mbps):
    return f"{mbps / 1000:g} Gbps" if mbps >= 1000 else f"{mbps:g} Mbps"


def _rate(ports: list) -> str:
    rates = sorted({p.get("rate-mbps") for p in ports if p.get("rate-mbps") is not None})
    return " / ".join(_fmt_rate(r) for r in rates)


def _test_name(nodeid: str) -> str:
    return re.sub(r"\[chromium-?", "[", nodeid.split("::")[-1]).replace("[]", "")


def rows(session: dict) -> List[list]:
    out = []
    for test in session.get("tests", []):
        if not _is_traffic(test):
            continue
        runs = _runs(test)
        note = (test.get("failure_message") or "").split("\n")[0][:300]
        if not runs:
            row = [None] * len(COLUMNS)
            row[:5] = [session["run_id"], _test_name(test["nodeid"]), "no run recorded", ALL_PORTS,
                       test["outcome"].upper()]
            row[_COL["Notes"]] = note
            out.append(row)
            continue
        checks = test["metrics"].get("checks", [])
        labels = [r["label"] for r in runs]
        for run in runs:
            ntg = run.get("ntg") or {}
            summary = ntg.get("summary") or {}
            mine = _checks_for(checks, run["label"], labels)
            reused = bool((run.get("wan") or {}).get("reused-from"))
            run_label = run["label"] + (" (reused)" if reused else "")
            sizes = _frame_sizes(test, run["label"])
            verdict = rt.ntg_verdict(ntg).upper()
            if rt.is_session_strike(ntg):
                # Connections, not frames: its figures are on the Session Strike sheet.
                row = [None] * len(COLUMNS)
                row[:6] = [session["run_id"], _test_name(test["nodeid"]), run_label, ALL_PORTS,
                           test["outcome"].upper(), verdict]
                row[_COL["Notes"]] = "Session Strike: " + rt.run_story(test, run)
                out.append(row)
                continue
            out.append([
                session["run_id"], _test_name(test["nodeid"]), run_label, ALL_PORTS,
                test["outcome"].upper(), verdict,
                _rate(ntg.get("configured-ports") or []),
                summary.get("tx-rate"), summary.get("rx-rate"),
                _verdict(mine, r"avg TX = configured rate"),
                sizes,
                summary.get("tx-frames"), summary.get("rx-frames"),
                _verdict(mine, r"frames (sent|received)$|frames delivered = NTG frames received"),
                summary.get("loss-pct"),
                _verdict(mine, r"loss %|frames lost", exclude=r"drop rate"),
                _ms(summary.get("avg-latency")),
                _verdict(mine, r"latency", exclude=r"Avg Latency card"),
                note,
            ])
            configured = {c["port-id"]: c.get("rate-mbps") for c in ntg.get("configured-ports") or []}
            for port in sorted(ntg.get("port") or [], key=lambda q: q["port-id"]):
                pid = port["port-id"]
                judged = {k: _judge(v) for k, v in _port_checks(mine, pid).items()}
                rate = configured.get(pid)
                out.append([
                    session["run_id"], _test_name(test["nodeid"]), run_label, f"Port {pid}",
                    _port_result(list(judged.values())), None,
                    _fmt_rate(rate) if rate is not None else None,
                    port.get("avg-tx-rate"), port.get("avg-rx-rate"), judged["rate"],
                    sizes,
                    port.get("tx-frames"), port.get("rx-frames"), judged["frames"],
                    port.get("loss-pct"), judged["loss"],
                    _ms(port.get("avg-latency")), judged["delay"],
                    None,
                ])
    return out


# --- writing --------------------------------------------------------------
def _fill(colour: str) -> PatternFill:
    return PatternFill("solid", fgColor=colour)


def _font(colour: str = TEXT, size: float = 10, bold: bool = False, mono: bool = False) -> Font:
    return Font(name=MONO if mono else FONT, size=size, bold=bold, color=colour)


def _blend(start: str, end: str, t: float) -> str:
    """The colour `t` (0..1) of the way from hex `start` to hex `end`."""
    a, b = (int(start[i:i + 2], 16) for i in (0, 2, 4)), (int(end[i:i + 2], 16) for i in (0, 2, 4))
    return "".join(f"{round(x + (y - x) * t):02X}" for x, y in zip(a, b))


def _pill(value):
    """(text colour, fill) for a PASS / FAIL / ... cell, None for others."""
    text = str(value or "")
    if text in PILLS:
        return PILLS[text]
    for key in (PASS, FAIL):
        if text.startswith(key):
            return PILLS[key]
    return None


# Rows of the banner above the table, and where the table starts.
_TITLE_ROW, _SUB_ROW, _BRAND_ROW, _SUMMARY_ROW, _HEADER_ROW = 1, 2, 3, 4, 6
# Numeric columns: number format, shown in the UI's monospace.
_NUMBERS = {"Frames sent": "#,##0", "Frames received": "#,##0", "Loss %": "0.00",
            "TX rate (Mbps)": "#,##0.0", "RX rate (Mbps)": "#,##0.0",
            "Avg delay (ms)": "0.000"}
_CENTERED = {"Port", "Result", "NTG verdict", "Rate", "Frames", "Loss", "Delay", "Line rate",
             "Frame size (B)"}


def _banner(ws, all_rows: List[list], chosen: List[dict], last_col: str) -> None:
    """Logo, title, the session and box, the brand gradient and the counts,
    on the NTG's page background, like its top bar."""
    width = len(COLUMNS)
    for row in range(_TITLE_ROW, _HEADER_ROW):
        for col in range(1, width + 1):
            ws.cell(row, col).fill = _fill(BG)
    ws.row_dimensions[_TITLE_ROW].height = 34
    ws.row_dimensions[_SUB_ROW].height = 18
    ws.row_dimensions[_BRAND_ROW].height = 4
    ws.row_dimensions[_SUMMARY_ROW].height = 24
    ws.row_dimensions[_HEADER_ROW - 1].height = 8

    try:  # Pillow draws the logo; without it the sheet just has no logo
        from openpyxl.drawing.image import Image
        logo = Image(str(LOGO))
        logo.height, logo.width = 40, round(40 * logo.width / logo.height)
        ws.add_image(logo, "A1")
    except Exception:
        ws.cell(_TITLE_ROW, 1, "APPOSITE").font = _font(NAVY, 14, bold=True)

    ws.merge_cells(f"C{_TITLE_ROW}:J{_TITLE_ROW}")
    title = ws.cell(_TITLE_ROW, 3, "Netropy Traffic Generator  ·  Test report")
    title.font = _font(NAVY, 16, bold=True)
    title.alignment = Alignment(vertical="center")

    first, last = chosen[0], chosen[-1]
    sessions_text = (f"Session {last['run_id']}" + (f" ({last['run_code']})" if last.get("run_code") else "")
                     if len(chosen) == 1 else f"{len(chosen)} sessions, {first['run_id']} to {last['run_id']}")
    versions = {}  # box -> its NTG versions across the sessions
    for s in chosen:
        box = re.sub(r"^https?://", "", s.get("target") or "?")
        versions.setdefault(box, set()).update({s["target_version"]} if s.get("target_version") else set())
    boxes = [f"{box} (NTG {', '.join(sorted(v))})" if v else box for box, v in sorted(versions.items())]
    ws.merge_cells(f"C{_SUB_ROW}:{last_col}{_SUB_ROW}")
    sub = ws.cell(_SUB_ROW, 3, f"{sessions_text}   ·   {'   |   '.join(boxes)}")
    sub.font = _font(TEXT_SEC, 10)
    sub.alignment = Alignment(vertical="center")

    stamp_col = width
    stamp = ws.cell(_TITLE_ROW, stamp_col, f"Generated {datetime.now():%b %d, %Y %I:%M %p}")
    stamp.font = _font(TEXT_SEC, 9)
    stamp.alignment = Alignment(horizontal="right", vertical="center")

    # The UI's --panel-gradient (cyan -> navy) as a thin line across the
    # sheet, one solid step per column: Excel's own gradient fill on a merged
    # row lands at the foot of the page in its PDF export.
    for col in range(1, width + 1):
        ws.cell(_BRAND_ROW, col).fill = _fill(_blend(CYAN, NAVY, (col - 1) / max(width - 1, 1)))

    results = [str(r[_COL["Result"]] or "") for r in all_rows if r[_COL["Port"]] == ALL_PORTS]
    counts = [("Runs", len(results), TEXT_SEC, SURFACE),
              ("Passed", results.count(PASS), GREEN_DARK, GREEN_LIGHT),
              ("Failed", sum(r in (FAIL, "ERROR") for r in results), DANGER_STRONG, DANGER_BG),
              ("Skipped", results.count("SKIP"), TEXT_MUTED, SURFACE_ALT)]
    for col, (label, n, colour, fill) in enumerate(counts, start=2):
        cell = ws.cell(_SUMMARY_ROW, col, f"{label}  {n}")
        cell.font = _font(colour, 10, bold=True)
        cell.fill = _fill(fill)
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = Border(*(Side(style="thin", color=BORDER),) * 4)


# --- the other sheets ------------------------------------------------------
SUMMARY_COLUMNS = [("Session", 18), ("Test", 44), ("Run", 14), ("Result", 10), ("NTG verdict", 11),
                   ("What happened", 110)]
FAILURE_COLUMNS = [("Session", 18), ("Test", 44), ("Outcome", 10), ("Kind", 30), ("Detail", 90),
                   ("Failed checks", 70)]
SS_COLUMNS = [("Session", 18), ("Test", 40), ("Run", 12), ("Result", 10), ("NTG verdict", 11),
              ("Opened", 12), ("Closed cleanly", 13), ("Failed", 10), ("Error %", 9), ("Peak", 9),
              ("Avg conn/s", 11), ("Server opened", 13), ("Server failed", 12), ("Notes", 60)]
_PILL_COLUMNS = {"Result", "NTG verdict", "Outcome"}
_WRAP_COLUMNS = {"What happened", "Detail", "Failed checks", "Notes", "Kind"}
_INT_COLUMNS = {"Opened", "Closed cleanly", "Failed", "Peak", "Server opened", "Server failed"}


def _sheet_title(ws, title: str, subtitle: str, width: int) -> int:
    """The report's title band on a plain sheet; returns the header row."""
    for row in (1, 2, 3):
        for col in range(1, width + 1):
            ws.cell(row, col).fill = _fill(BG)
    ws.row_dimensions[1].height, ws.row_dimensions[2].height, ws.row_dimensions[3].height = 30, 18, 4
    cell = ws.cell(1, 1, title)
    cell.font, cell.alignment = _font(NAVY, 15, bold=True), Alignment(vertical="center")
    cell = ws.cell(2, 1, subtitle)
    cell.font, cell.alignment = _font(TEXT_SEC, 10), Alignment(vertical="center")
    for col in range(1, width + 1):
        ws.cell(3, col).fill = _fill(_blend(CYAN, NAVY, (col - 1) / max(width - 1, 1)))
    return 5


def _table(ws, top: int, columns: list, data: List[list]) -> None:
    """A table in the report's style: slate header, pill-coloured verdict
    columns, wrapped text columns, row height grown to fit."""
    line = Side(style="thin", color=ROW_LINE)
    names = [name for name, _ in columns]
    for col, (name, width) in enumerate(columns, start=1):
        ws.column_dimensions[get_column_letter(col)].width = width
        cell = ws.cell(top, col, name.upper())
        cell.font, cell.fill = _font(TEXT_SEC, 9, bold=True), _fill(SURFACE)
        cell.border = Border(top=Side(style="thin", color=BORDER), bottom=Side(style="medium", color=BORDER))
        cell.alignment = Alignment(horizontal="center" if name in _PILL_COLUMNS else "left",
                                   vertical="center", wrap_text=True)
    ws.row_dimensions[top].height = 24
    for r, values in enumerate(data, start=top + 1):
        lines = 1
        for col, value in enumerate(values, start=1):
            name, width = columns[col - 1]
            cell = ws.cell(r, col, value)
            cell.border = Border(bottom=line)
            wrap = name in _WRAP_COLUMNS
            cell.alignment = Alignment(vertical="top" if wrap else "center", wrap_text=wrap,
                                       horizontal="center" if name in _PILL_COLUMNS else None)
            pill = _pill(value) if name in _PILL_COLUMNS else None
            if pill:
                cell.font, cell.fill = _font(pill[0], 9, bold=True), _fill(pill[1])
            elif name in _INT_COLUMNS or name in ("Error %", "Avg conn/s"):
                cell.font = _font(TEXT, 10, mono=True)
                cell.number_format = "#,##0" if name in _INT_COLUMNS else "0.00"
                cell.alignment = Alignment(horizontal="right", vertical="center")
            elif name == "Test":
                cell.font = _font(NAVY, 10, bold=True)
            elif name in ("Session", "Run"):
                cell.font = _font(TEXT_SEC, 9, mono=name == "Session")
            else:
                cell.font = _font(TEXT, 10 if name == "What happened" else 9)
            if wrap and value:
                lines = max(lines, -(-len(str(value)) // int(width * 1.1)) + str(value).count("\n"))
        ws.row_dimensions[r].height = max(20, 13 * lines + 4)
    last = get_column_letter(len(columns))
    ws.freeze_panes = ws.cell(top + 1, 3)
    ws.auto_filter.ref = f"A{top}:{last}{top + max(len(data), 1)}"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.sheet_view.showGridLines = False


def summary_rows(chosen: List[dict]) -> List[list]:
    """One row per traffic run (failures first) and per other non-passing test."""
    out, later = [], []
    for session in chosen:
        for test in session.get("tests", []):
            runs = ((test.get("metrics") or {}).get("runs")) or []
            for run in runs:
                row = [session["run_id"], rt.test_name(test["nodeid"]), run.get("label"),
                       test["outcome"].upper(), rt.ntg_verdict(run.get("ntg") or {}).upper(),
                       rt.run_story(test, run)]
                (out if test["outcome"] != "pass" else later).append(row)
            if test.get("metrics") and not runs:
                out.append([session["run_id"], rt.test_name(test["nodeid"]), "no run recorded",
                            test["outcome"].upper(), None,
                            "No run was recorded on its summary sheet. " + rt.first_line(test.get("failure_message"))])
        for f in rt.failures(session):
            if f["outcome"] != "SKIP" and not any(r[1] == f["test"] for r in out):
                out.append([session["run_id"], f["test"], None, f["outcome"], None,
                            f"{f['kind'][0].upper() + f['kind'][1:]}: {f['message']}"])
    return out + later


def failure_rows(chosen: List[dict]) -> List[list]:
    return [[f["session"], f["test"], f["outcome"], f["kind"], f["message"], "\n".join(f["checks"])]
            for session in chosen for f in rt.failures(session)]


def session_strike_rows(chosen: List[dict]) -> List[list]:
    out = []
    for session in chosen:
        for test in session.get("tests", []):
            for run in ((test.get("metrics") or {}).get("runs")) or []:
                ntg = run.get("ntg") or {}
                if not rt.is_session_strike(ntg):
                    continue
                s, server = ntg.get("summary") or {}, (ntg.get("summary") or {}).get("server") or {}
                checks = (test.get("metrics") or {}).get("checks") or []
                labels = [r.get("label") for r in test["metrics"]["runs"]]
                bad = rt.failed_checks(checks, run.get("label"), labels)
                out.append([session["run_id"], rt.test_name(test["nodeid"]), run.get("label"),
                            test["outcome"].upper(), rt.ntg_verdict(ntg).upper(),
                            s.get("connections-total"), s.get("connections-completed"),
                            s.get("connections-failed"), s.get("connection-error-pct"),
                            s.get("connections-peak"), s.get("avg-cps"),
                            server.get("connections-total"), server.get("connections-failed"),
                            "; ".join(rt.describe_check(c) for c in bad)])
    return out


def _add_sheets(wb, chosen: List[dict]) -> None:
    """Summary (first), Failures, and Session Strike when there are runs."""
    boxes = sorted({re.sub(r"^https?://", "", s.get("target") or "?")
                    + (f" (NTG {s['target_version']})" if s.get("target_version") else "") for s in chosen})
    sessions_text = (chosen[-1]["run_id"] if len(chosen) == 1
                     else f"{len(chosen)} sessions, {chosen[0]['run_id']} to {chosen[-1]['run_id']}")
    totals = {k: sum(rt.counts(s)[k] for s in chosen) for k in ("passed", "failed", "errors", "skipped", "system")}
    counts = (f"{totals['passed']} passed · {totals['failed']} failed · {totals['errors']} errors · "
              f"{totals['skipped']} skipped" + (f" · {totals['system']} were the unit, not the test"
                                                if totals["system"] else ""))
    ws = wb.create_sheet("Summary", 0)
    ws.sheet_properties.tabColor = CYAN
    top = _sheet_title(ws, "Netropy Traffic Generator  ·  What happened",
                       f"{sessions_text}   ·   {'   |   '.join(boxes)}   ·   {counts}", len(SUMMARY_COLUMNS))
    _table(ws, top, SUMMARY_COLUMNS, summary_rows(chosen))
    wb.active = 0

    ws = wb.create_sheet("Failures", 1)
    ws.sheet_properties.tabColor = DANGER_STRONG
    rows_ = failure_rows(chosen)
    top = _sheet_title(ws, "Tests that didn't pass",
                       "Test failure: the product didn't do what the test expects.  System failure: the unit "
                       "itself was unhealthy.  Skip: the test couldn't run here (why is in Kind).",
                       len(FAILURE_COLUMNS))
    _table(ws, top, FAILURE_COLUMNS, rows_ or [[None, "Every test passed.", None, None, None, None]])

    ss = session_strike_rows(chosen)
    if ss:
        ws = wb.create_sheet("Session Strike")
        ws.sheet_properties.tabColor = ACCENT
        top = _sheet_title(ws, "Session Strike runs",
                           "Connections, client side (server side where the server parts reported it). "
                           "Failed connections and error % are recorded, not yet a pass/fail threshold.",
                           len(SS_COLUMNS))
        _table(ws, top, SS_COLUMNS, ss)


def write(all_rows: List[list], out: Path, chosen: Optional[List[dict]] = None) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "Test runs"
    ws.sheet_properties.tabColor = NAVY
    ws.sheet_view.showGridLines = False
    last_col = get_column_letter(len(COLUMNS))
    _banner(ws, all_rows, chosen or [{"run_id": "—"}], last_col)

    # Table header: the NTG tables' small bold capitals on the card surface.
    line, header_line = Side(style="thin", color=ROW_LINE), Side(style="medium", color=BORDER)
    for col, (name, width) in enumerate(COLUMNS, start=1):
        ws.column_dimensions[get_column_letter(col)].width = width
        cell = ws.cell(_HEADER_ROW, col, name.upper())
        cell.font = _font(TEXT_SEC, 9, bold=True)
        cell.fill = _fill(SURFACE)
        cell.border = Border(top=Side(style="thin", color=BORDER), bottom=header_line)
        cell.alignment = Alignment(horizontal="center" if name in _CENTERED else "left",
                                   vertical="center", wrap_text=True)
    ws.row_dimensions[_HEADER_ROW].height = 30

    names = [name for name, _ in COLUMNS]
    notes_width = dict(COLUMNS)["Notes"]
    for r, values in enumerate(all_rows, start=_HEADER_ROW + 1):
        # Tall enough for its wrapped note (about 1.1 characters per unit of
        # column width at 9 pt), so a note never spills over the next row.
        note = str(values[names.index("Notes")] or "")
        ws.row_dimensions[r].height = max(20, 12 * -(-len(note) // int(notes_width * 1.1)) + 4)
        for col, value in enumerate(values, start=1):
            name = names[col - 1]
            cell = ws.cell(r, col, value)
            cell.border = Border(bottom=line)
            cell.alignment = Alignment(vertical="center",
                                       horizontal="center" if name in _CENTERED else None,
                                       wrap_text=name == "Notes")
            pill = _pill(value) if name in _CENTERED else None
            if pill:
                cell.font, cell.fill = _font(pill[0], 9, bold=True), _fill(pill[1])
            elif name in _NUMBERS:
                cell.font, cell.number_format = _font(TEXT, 10, mono=True), _NUMBERS[name]
                cell.alignment = Alignment(horizontal="right", vertical="center")
            elif name == "Test":
                cell.font = _font(NAVY, 10, bold=True)
            elif name in ("Session", "Run"):
                cell.font = _font(TEXT_SEC, 9, mono=name == "Session")
            elif name == "Notes":
                cell.font = _font(TEXT_MUTED, 9)
            else:
                cell.font = _font(TEXT, 10)
            # A run's "All ports" row is banded like an NTG card row; its port
            # rows below it are lighter, the repeated session/test/run greyed.
            if values[_COL["Port"]] == ALL_PORTS:
                if not pill:
                    cell.fill = _fill(SURFACE_ALT)
                cell.border = Border(top=Side(style="thin", color=BORDER), bottom=line)
                if name == "Port":
                    cell.font = _font(TEXT_SEC, 9, bold=True)
            elif name in ("Session", "Test", "Run"):
                cell.font = _font(TEXT_MUTED, 9, mono=name == "Session")
            elif name == "Port":
                cell.font = _font(NAVY, 10, bold=True)

    footer = _HEADER_ROW + len(all_rows) + 2
    ws.merge_cells(f"A{footer}:{last_col}{footer}")
    cell = ws.cell(footer, 1, f"Powered by Apposite Technologies © {datetime.now():%Y}  ·  Netropy Traffic Generator")
    cell.font = _font(TEXT_MUTED, 9)
    cell.alignment = Alignment(horizontal="center")

    ws.freeze_panes = ws.cell(_HEADER_ROW + 1, 3)
    ws.auto_filter.ref = f"A{_HEADER_ROW}:{last_col}{_HEADER_ROW + max(len(all_rows), 1)}"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = f"{_HEADER_ROW}:{_HEADER_ROW}"
    _add_sheets(wb, chosen or [])
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out


# --- email ----------------------------------------------------------------
# Arguments come in through argv, never spliced into the script text.
OUTLOOK_SEND = """
on run argv
    set {theSubject, theBody, theFile} to items 1 thru 3 of argv
    tell application "Microsoft Outlook"
        set msg to make new outgoing message with properties {subject:theSubject, plain text content:theBody}
        repeat with theAddress in items 4 thru -1 of argv
            make new to recipient at msg with properties {email address:{address:(theAddress as text)}}
        end repeat
        make new attachment at msg with properties {file:(POSIX file theFile)}
        send msg
    end tell
end run
"""


def _send_with_outlook(subject: str, body: str, path: Path, to: List[str]) -> None:
    if sys.platform != "darwin":
        sys.exit("REPORT_EMAIL_VIA=outlook needs Outlook for Mac")
    done = subprocess.run(["osascript", "-", subject, body, str(path.resolve()), *to],
                          input=OUTLOOK_SEND, capture_output=True, text=True, timeout=120)
    if done.returncode:
        sys.exit(f"Outlook didn't send it: {done.stderr.strip() or done.stdout.strip()}\n"
                 "Check Outlook's Drafts / Outbox for a leftover copy.")


def email(path: Path, all_rows: List[list], to: List[str], dry_run: bool,
          chosen: Optional[List[dict]] = None) -> None:
    via = (os.environ.get("REPORT_EMAIL_VIA") or "smtp").lower()
    host, sender = os.environ.get("SMTP_HOST"), os.environ.get("REPORT_EMAIL_FROM") or os.environ.get("SMTP_USER")
    if not to:
        sys.exit("No recipients: set REPORT_EMAIL_TO in .env or pass --to")
    if via not in ("smtp", "outlook"):
        sys.exit(f"REPORT_EMAIL_VIA={via!r}: use smtp or outlook")
    if via == "smtp" and not dry_run and not (host and sender):
        sys.exit("Email not configured: set SMTP_HOST and REPORT_EMAIL_FROM (or SMTP_USER) in .env, "
                 "or REPORT_EMAIL_VIA=outlook")
    runs = [r for r in all_rows if r[_COL["Port"]] == ALL_PORTS]
    failed = sum(1 for r in runs if r[_COL["Result"]] != "PASS")
    msg = EmailMessage()
    msg["Subject"] = f"Netropy test runs: {len(runs) - failed}/{len(runs)} passed ({path.stem})"
    msg["From"] = "Outlook signed-in account" if via == "outlook" else (sender or "REPORT_EMAIL_FROM-not-set")
    msg["To"] = ", ".join(to)
    if chosen:
        lines = [line for session in chosen for line in rt.session_lines(session) + [""]]
    else:
        lines = [f"{r[1]} [{r[2]}]: {r[_COL['Result']]}" for r in runs]
    msg.set_content("Attached: " + path.name + "\n\n" + "\n".join(lines).rstrip() + "\n")
    if via == "outlook" and not dry_run:
        _send_with_outlook(msg["Subject"], msg.get_body().get_content(), path, to)
        print(f"Sent {path.name} to {msg['To']} via Outlook")
        return
    msg.add_attachment(path.read_bytes(), maintype="application",
                       subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet", filename=path.name)
    if dry_run:
        print(f"--- dry run, not sent ---\nFrom: {msg['From']}\nTo: {msg['To']}\n"
              f"Subject: {msg['Subject']}\nAttachment: {path.name}\n\n{msg.get_body().get_content()}")
        return
    with smtplib.SMTP(host, int(os.environ.get("SMTP_PORT") or 587), timeout=30) as smtp:
        # Verify the server's certificate and name before the password goes over the link.
        smtp.starttls(context=ssl.create_default_context())
        if os.environ.get("SMTP_USER"):
            smtp.login(os.environ["SMTP_USER"], os.environ.get("SMTP_PASS", ""))
        smtp.send_message(msg)
    print(f"Emailed {path.name} to {msg['To']}")


def main() -> None:
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    which = parser.add_mutually_exclusive_group()
    which.add_argument("--run", help="a session id from results/history (default: the latest with traffic runs)")
    which.add_argument("--all", action="store_true", help="every session with traffic runs")
    parser.add_argument("--out", type=Path, help="output .xlsx (default results/excel/<session>.xlsx)")
    parser.add_argument("--email", action="store_true", help="email the workbook to REPORT_EMAIL_TO")
    parser.add_argument("--to", help="comma-separated recipients; overrides REPORT_EMAIL_TO")
    parser.add_argument("--dry-run", action="store_true", help="with --email: print the email, don't send")
    args = parser.parse_args()

    chosen = sessions(args.run, args.all)
    all_rows = [row for session in chosen for row in rows(session)]
    name = "all-sessions" if args.all else chosen[-1]["run_id"]
    path = write(all_rows, args.out or OUT_DIR / f"{name}.xlsx", chosen)
    runs = sum(1 for r in all_rows if r[_COL["Port"]] == ALL_PORTS)
    print(f"Wrote {path} ({runs} runs, {len(all_rows) - runs} port rows)")
    if args.email:
        to = [a.strip() for a in (args.to or os.environ.get("REPORT_EMAIL_TO", "")).split(",") if a.strip()]
        email(path, all_rows, to, args.dry_run, chosen)


if __name__ == "__main__":
    main()
