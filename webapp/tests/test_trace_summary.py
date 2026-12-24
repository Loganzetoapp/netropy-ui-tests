"""Typed values never reach a trace summary: it is written into
netropy-ui-findings.md (tracked in git) and sent to the Claude API."""
import json
import zipfile

from webapp.trace_summary import extract_trace_summary, redact_params


def _trace(tmp_path, actions):
    events = []
    for n, (method, params) in enumerate(actions, 1):
        events.append({"type": "before", "callId": f"call@{n}", "class": "Frame",
                       "method": method, "params": params})
        events.append({"type": "after", "callId": f"call@{n}"})
    path = tmp_path / "trace.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("trace.trace", "\n".join(json.dumps(e) for e in events))
    return path


def test_typed_values_are_blanked_and_the_rest_kept(tmp_path):
    summary = extract_trace_summary(_trace(tmp_path, [
        ("fill", {"selector": "input[type=password]", "value": "hunter2"}),
        ("type", {"text": "s3cret"}),
        ("click", {"selector": "text=Save"}),
    ]))
    assert "hunter2" not in summary and "s3cret" not in summary
    assert summary.count("<redacted>") == 2
    assert "text=Save" in summary and "input[type=password]" in summary


def test_keyboard_typing_is_blanked_too(tmp_path):
    summary = extract_trace_summary(_trace(tmp_path, [
        ("keyboardType", {"text": "pa55"}), ("keyboardInsertText", {"text": "w0rd"}),
    ]))
    assert "pa55" not in summary and "w0rd" not in summary


def test_other_methods_pass_through():
    assert redact_params("click", {"value": "x"}) == {"value": "x"}
    assert redact_params(None, None) is None


def test_redact_returns_a_copy():
    params = {"selector": "#pw", "value": "hunter2"}
    assert redact_params("fill", params) == {"selector": "#pw", "value": "<redacted>"}
    assert params["value"] == "hunter2"


# --- typed values in Playwright's call log (failure messages) -------------

_CALL_LOG = (
    "TimeoutError: Locator.fill: Timeout 30000ms exceeded.\n"
    "Call log:\n"
    '  - Fill "hunter2" with timeout 30000ms\n'
    '  - waiting for get_by_placeholder("password")\n'
    '    - locator resolved to <input type="password" placeholder="password"/>\n'
    '    - fill("hunter2")\n'
    '    - elementHandle.type("s3cret")\n'
    '  - Type "s3cret"\n'
    '  - Insert "w0rd"\n'
    '  - Expect "to_have_count" with timeout 10000ms\n'
)


def test_call_log_typed_values_are_blanked():
    from webapp.trace_summary import redact_call_log

    out = redact_call_log(_CALL_LOG)

    for secret in ("hunter2", "s3cret", "w0rd"):
        assert secret not in out
    assert 'Fill "<redacted>" with timeout 30000ms' in out
    assert 'fill("<redacted>")' in out and 'elementHandle.type("<redacted>")' in out
    assert 'get_by_placeholder("password")' in out  # where it failed is kept
    assert 'Expect "to_have_count" with timeout 10000ms' in out
    assert redact_call_log(None) is None and redact_call_log("") == ""
