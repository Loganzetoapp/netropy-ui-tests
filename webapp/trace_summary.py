"""Boils a Playwright trace.zip down to compact, embeddable evidence: the
action sequence (with pass/fail per step), any JS/console errors, and any
non-2xx network responses — the same kind of thing a human would pull out
in the trace viewer, without linking to the (often multi-MB, partly
binary) zip itself.

Factored out of `webapp/failure_review.py` (which writes this into the
findings doc's pending-review queue) so a later run-detail endpoint can
reuse the exact same trace parsing rather than duplicating it.
"""
from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path
from typing import Optional

MAX_TRACE_SUMMARY_CHARS = 8000

# Actions whose params carry what was typed: Locator.fill / type /
# pressSequentially, and page.keyboard.type() / insert_text(), which the
# trace records as the page's keyboardType / keyboardInsertText.
TYPING_METHODS = frozenset({"fill", "type", "pressSequentially", "keyboardType", "keyboardInsertText"})
TYPED_KEYS = ("value", "text")
REDACTED = "<redacted>"


def redact_params(method: Optional[str], params: Optional[dict]) -> Optional[dict]:
    """A copy of an action's params with anything typed blanked. The
    summary goes into netropy-ui-findings.md (tracked in git) and to the
    Claude API, and a test may type a password into a field."""
    if params is None:
        return None
    if method not in TYPING_METHODS:
        return dict(params)
    return {k: (REDACTED if k in TYPED_KEYS else v) for k, v in params.items()}


# The same typed text in Playwright's call log, which the Python client
# appends to an action's error, so it reaches junit's failure message and
# from there results/history (tracked in git), the findings file and the
# Claude review: the call's title (`Fill "x" with timeout 30000ms`, also
# Type / Insert) and the action once the element resolved (`fill("x")`,
# `elementHandle.type("x")`). The value runs to the line's last quote.
_TYPED_IN_CALL_LOG = (
    re.compile(r'(?P<lead>\b(?:Fill|Type|Insert) ")(?P<value>.*)(?P<end>"(?: with timeout \d+ms)?[ \t]*)$', re.M),
    re.compile(r'(?P<lead>\b(?:fill|elementHandle\.type)\(")(?P<value>.*)(?P<end>"\)[ \t]*)$', re.M),
)


def redact_call_log(text: Optional[str]) -> Optional[str]:
    """`text` (a failure message) with typed values in its call log blanked."""
    if not text:
        return text
    for pattern in _TYPED_IN_CALL_LOG:
        text = pattern.sub(lambda m: m.group("lead") + REDACTED + m.group("end"), text)
    return text


def extract_trace_summary(trace_zip_path: Path) -> str:
    """Boil a Playwright trace.zip down to the same kind of evidence a
    human would pull out in the trace viewer: the action sequence (with
    pass/fail per step), any JS/console errors, and any non-2xx network
    responses — compact enough to embed directly in the findings doc
    instead of just linking to the (often multi-MB, partly binary) zip."""
    lines: list[str] = []
    try:
        with zipfile.ZipFile(trace_zip_path) as zf:
            names = zf.namelist()
            trace_name = next((n for n in names if n.endswith("trace.trace")), None)
            network_name = next((n for n in names if n.endswith("trace.network")), None)

            if trace_name:
                actions: dict[str, dict] = {}
                order: list[str] = []
                for raw in zf.read(trace_name).decode("utf-8").splitlines():
                    if not raw.strip():
                        continue
                    try:
                        ev = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    t = ev.get("type")
                    if t == "before":
                        call_id = ev["callId"]
                        actions[call_id] = {
                            "label": f"{ev.get('class')}.{ev.get('method')}"
                                 f"({redact_params(ev.get('method'), ev.get('params'))})"
                        }
                        order.append(call_id)
                    elif t == "after":
                        call_id = ev.get("callId")
                        if call_id in actions and ev.get("error"):
                            actions[call_id]["error"] = ev["error"]
                    elif t == "event" and ev.get("method") == "pageError":
                        msg = (
                            ev.get("params", {})
                            .get("error", {})
                            .get("error", {})
                            .get("message")
                        )
                        if msg:
                            lines.append(f"Page error (JS exception): {msg}")
                    elif t == "console" and ev.get("messageType") == "error":
                        lines.append(f"Console error: {ev.get('text')}")

                if order:
                    lines.append("Action sequence:")
                    for call_id in order:
                        a = actions[call_id]
                        marker = f"  FAILED: {a['error']['message']}" if a.get("error") else ""
                        lines.append(f"  {a['label']}{marker}")

            if network_name:
                failing = []
                for raw in zf.read(network_name).decode("utf-8").splitlines():
                    if not raw.strip():
                        continue
                    try:
                        ev = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    snap = ev.get("snapshot", {})
                    resp = snap.get("response", {})
                    status = resp.get("status")
                    if isinstance(status, int) and status >= 400:
                        req = snap.get("request", {})
                        failing.append(
                            f"{req.get('method')} {req.get('url')} -> "
                            f"{status} {resp.get('statusText')}"
                        )
                if failing:
                    lines.append("")
                    lines.append("Non-2xx network responses:")
                    lines.extend(f"  {f}" for f in failing)
    except (OSError, KeyError, zipfile.BadZipFile) as exc:
        return f"(trace could not be read: {exc})"

    text = "\n".join(lines)
    if len(text) > MAX_TRACE_SUMMARY_CHARS:
        text = text[:MAX_TRACE_SUMMARY_CHARS] + "\n...(truncated)"
    return text or "(no notable events found in trace)"
