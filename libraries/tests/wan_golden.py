"""Recorded WAN runs as test data: the summary sheets of the 2026-12-24
batch (T15-T21, NTG 5.0.35, emulator 5.1.6), replayed through the WAN
checks without a box. A replay has to record what the run recorded then.

    python -m libraries.tests.wan_golden results/golden/2026-12-wan-batch

rewrites data/wan-batch-2026-12.json from a folder of results/metrics/
sheets. T22's sheets are left out: its checks are its own (matrix.py)."""
import json
import re
import sys
from pathlib import Path
from typing import List

from libraries import wan_checks
from libraries.run_metrics import RunMetrics
from libraries.traffic_engine import RunResult
from libraries.wan_checks import WanRun
from libraries.wan_path_spec import Impairment, WanPathSpec

DATA = Path(__file__).parent / "data" / "wan-batch-2026-12.json"
AREA = re.compile(r"^tests/(t1[5-9]|t2[01])_")
_WAN_KEYS = ("delta", "per-path", "marks", "reused-from")
_SAMPLE_KEYS = ("port-id", "tx-rate", "rx-rate", "avg-latency")
_NUM = r"([\d.]+)"
# Each part of Impairment.describe()'s text -> the fields it came from.
_DESCRIBED = (
    ("delay", rf"constant {_NUM} ms", ("delay_ms",)),
    ("delay", rf"normal, mean {_NUM} ms, σ {_NUM} ms", ("delay_ms", "jitter_ms")),
    ("delay", rf"uniform {_NUM}-{_NUM} ms", ("delay_ms", "delay_max_ms")),
    ("loss", rf"random {_NUM} %", ("loss_pct",)),
    ("bandwidth", rf"{_NUM} Mbps", ("bandwidth_mbps",)),
    ("outage", rf"{_NUM} s every {_NUM} s", ("outage_s", "outage_every_s")),
    ("reordering", rf"{_NUM} % by {_NUM} frames", ("reorder_pct", "reorder_offset")),
    ("duplication", rf"{_NUM} %", ("duplicate_pct",)),
)


def load() -> List[dict]:
    return json.loads(DATA.read_text(encoding="utf-8"))


def trim(sheet: dict) -> dict:
    """The part of a sheet the checks read, plus the checks it recorded.
    No `unit`: that holds the box's address."""
    runs = []
    for i, run in enumerate(sheet["runs"]):
        # Only the last run (the impaired one) is judged second by second.
        samples = ((run.get("series") or {}).get("ntg") or []) if i == len(sheet["runs"]) - 1 else []
        runs.append({
            "label": run["label"], "ntg": run["ntg"],
            "wan": {k: v for k, v in (run.get("wan") or {}).items() if k in _WAN_KEYS},
            "samples": [{"at": s["at"], "port": [{k: p[k] for k in _SAMPLE_KEYS if k in p}
                                                 for p in s.get("port") or []]} for s in samples],
        })
    return {"test": sheet["test"], "impairment": sheet["impairment"], "runs": runs, "checks": sheet["checks"]}


def path_spec(described: dict) -> WanPathSpec:
    """The spec behind one path of a sheet's `impairment` block."""
    return WanPathSpec(described["path"], _impairment(described["a-to-b"]), _impairment(described["b-to-a"]))


def _impairment(described: dict) -> Impairment:
    fields = {}
    for part, pattern, names in _DESCRIBED:
        match = re.match(pattern, described.get(part, ""))
        if match:
            fields.update({name: int(value) if name == "reorder_offset" else float(value)
                           for name, value in zip(names, match.groups())})
    if "may reorder" in described.get("delay", ""):
        fields["allow_reordering"] = True
    impairment = Impairment(**fields)
    assert impairment.describe() == described, f"can't read {described} back"
    return impairment


def replay(sheet: dict) -> List[dict]:
    """The checks today's code records for the sheet's runs, as the sheet
    would store them."""
    metrics = RunMetrics(sheet["test"])
    runs = [_run(run, sheet["test"]) for run in sheet["runs"]]
    for run, recorded in zip(runs, sheet["runs"]):
        if "reused-from" not in recorded["wan"]:  # checked by the test that measured it
            wan_checks.check_frame_accounting(metrics, run)
    _check(metrics, sheet, runs[0], runs[-1])
    return json.loads(json.dumps(metrics.record["checks"]))


def _run(run: dict, test: str) -> WanRun:
    wan = run["wan"]
    result = RunResult(testbed="", verdict="pass", row_text="", ntg=run["ntg"], samples=run["samples"])
    return WanRun(run["label"], test, result, wan.get("delta") or {},
                  per_path=wan.get("per-path") or {}, marks=wan.get("marks") or {})


def _check(metrics: RunMetrics, sheet: dict, base: WanRun, run: WanRun) -> None:
    """The check_* call the sheet's test makes."""
    test, impairment = sheet["test"], sheet["impairment"]
    area = AREA.match(test).group(1)
    if area == "t21":
        routes = {flow: path_spec(p) for flow, p in enumerate(impairment["routes"].values())}
        wan_checks.check_per_stream(metrics, run, base, routes)
        return
    path = path_spec(impairment)
    if area == "t15":
        wan_checks.check_delay(metrics, run, base, path)
    elif area == "t16":
        wan_checks.check_loss(metrics, run, base, path)
    elif area == "t17":
        wan_checks.check_bandwidth(metrics, run, base, path)
    elif area == "t20":
        wan_checks.check_preset(metrics, run, base, path)
    elif "test_t18_jitter.py" in test:
        wan_checks.check_jitter(metrics, run, base, path)
    elif "test_t18_duplicate_reorder.py" in test:
        wan_checks.check_sequence(metrics, run, path)
    elif "test_t19_change_mid_run.py" in test:
        wan_checks.check_change(metrics, run, base, path, path_spec(impairment["then"]))
    elif "test_t19_long_delay_drain.py" in test:
        wan_checks.check_drain(metrics, run, base, path)
    elif "test_t19_outage.py" in test:
        wan_checks.check_outage(metrics, run, path)
    else:
        raise KeyError(f"no check known for {test}")


def main(folder: str) -> None:
    sheets = [json.loads(p.read_text(encoding="utf-8")) for p in Path(folder).glob("*.json")]
    kept = sorted((trim(s) for s in sheets if AREA.match(s["test"])), key=lambda s: s["test"])
    lines = [json.dumps(s, ensure_ascii=False, separators=(",", ":")) for s in kept]
    DATA.write_text("[\n" + ",\n".join(lines) + "\n]\n", encoding="utf-8")
    print(f"{DATA}: {len(kept)} sheets")


if __name__ == "__main__":
    main(sys.argv[1])
