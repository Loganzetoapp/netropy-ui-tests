# Refactor Phase 4 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Finish the refactor: selectors out of the hardware-free tests and kept out, the WAN checks split from the WAN bench, one way to configure a testbed, a T3 teardown that can't release someone else's port, and tested pytest hooks.

**Architecture:** Eight small PRs, one area each, stacked on PR #8 (or off `main` once #4–#8 are merged). Each starts with something that fails or pins today's behaviour (a lowered selector count, recorded WAN runs, a call-sequence snapshot, a pytester suite), then moves code. The five steps of the spec's Phase 4 map to tasks 1–2 (WAN), 3–8 (selectors), 9–10 (editor paths), 11 (T3), 12–13 (hooks).

**Tech Stack:** Python 3.9.6 (`.venv`), pytest 8.4 + pytest-playwright (sync), `pytester`, `ast`; ruff 0.12.

**Spec:** `docs/superpowers/specs/2026-12-23-refactor-design.md`, "Phase 4", plus its goals, non-goals, anti-goals and 10 invariants. Phases 0–3 are done (`2026-12-23-refactor.md`).

## What the code looks like today (measured 2026-12-24)

- The test files hold 192 selector calls: 150 in hardware-free files, 42 in stateful ones (T10–T12 34, T3 8).
- **82 of the 150 are in the 14 tests skipped as `removed_in_5014`**, which never run. That includes all 23 in T8, so T8 needs no PR. Whether to retire or re-target those tests is Travis's call (spec non-goal); the ratchet holds their count until then.
- The 68 live ones: T6 19, T4 18, T1 16, T7 6, T5 4, T2 3, T9 2. T2 and T9 aren't in the spec's list and stay as they are. This plan takes 68 to 8: the 5 in T2/T9, and 3 one-off message assertions (CLAUDE.md allows those).
- The 21 recorded T15–T21 sheets in `results/golden/2026-12-wan-batch/` replay through today's check code with **289 of 289 checks identical**. So the WAN split is provable offline, with no emulator license needed.

## Global Constraints

- Python 3.9: no `X | Y` at runtime, no `match`. No new runtime dependency. No `ruff format`, no renames of modules, folders or tests.
- The 400 collected test IDs do not change in this plan.
- Never `pytest -m stateful` without Logan's explicit OK for that run (the asks are listed below). Never two pytest sessions at once. Never "Reset All". Unit suites never touch a box, `results/history` or `results/artifacts`.
- Selectors move as they are: same role, name and scope. If one no longer matches on the box, that's a UI change: fix it in `libraries/` and say so in the PR.
- A product bug found on the way is reported to Logan; the test is not changed to pass.
- A behaviour change gets its own commit, named as one.
- Every commit: `make check` green first; message ends with `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`.
- Claude opens each PR, Logan merges it. Logan approves the start of each PR.
- **Lab check** = the block below with the PR's `AREA`, 13–17 minutes of box time, then `git add results/history && git commit -m "chore(results): <area> lab check"`. Expected every time: `tests/t0_library` 48 passed, 1 skipped, plus the area's line in the PR heading. Any other result stops the PR.

```bash
for i in 1 2 3; do .venv/bin/python -m pytest tests/t0_library; .venv/bin/python -m pytest tests/AREA; done
```

## Runs that need Logan's OK (each asked when its PR gets there)

| PR | Run | What it does on the box | If the answer is no |
|---|---|---|---|
| F | `test_t15_delay_only.py`, once, before the license lapses 2027-01-02 | one NTG run through emulator Engine 1 | merge on the replay alone |
| K | `test_t10_facade_examples.py`, once | one NTG run on Ports 1/2 | merge on the snapshots and t0 |
| L | the three T3 reservation tests, 3 times | reserves one free port by hand and releases it; no traffic | merge on the unit tests, and say it's unverified |

## Review Focus

1. **A colleague signs in with the same login and takes the port after a T3 test released it.** Expected: teardown leaves it alone. Test in Task 11.
2. **The hooks get registered twice** (root `conftest.py` and `tests/conftest.py`). The run would then refuse itself with its own lab lock. Expected: `make check` fails first. Test in Task 13.
3. **The emulator returns no counters, or a saved run has no per-second samples.** Expected: the checks are recorded as failed; nothing raises and nothing passes. Test in Task 1.
4. **A selector written as a shortcut** (`page.click("#save")`, `page.fill("#ip", "x")`). Expected: the ratchet counts it like any other. Test in Task 3.
5. **Selectors are removed but the reference isn't lowered.** Expected: the ratchet fails and gives the new number, so the gain can't be lost later. Test in Task 3.

---

## PR F: the WAN checks (branch `refactor/p4a-wan-checks`; AREA: none, `tests/t0_library` 3 times)

### Task 1: Pin the WAN checks with the recorded runs

**Files:**
- Create: `libraries/tests/wan_golden.py`, `libraries/tests/data/wan-batch-2026-12.json` (about 290 KB), `libraries/tests/test_wan_checks_golden.py`

**Interfaces:**
- Produces, in `wan_golden.py`: `load() -> List[dict]`; `replay(sheet: dict) -> List[dict]` (the checks the current code records, JSON round-tripped); `path_spec(described: dict) -> WanPathSpec` (reads `WanPathSpec.describe()` text back); `trim(sheet: dict) -> dict`; `python -m libraries.tests.wan_golden <folder>` rewrites the data file.

- [ ] **Step 1: Write `wan_golden.py` and generate the data file from `results/golden/2026-12-wan-batch`**

T15–T21 only (21 sheets; T22 has its own checks in `matrix.py`), one sheet per line, sorted by test ID. `trim` keeps `test`, `impairment`, `checks`, and per run `label`, `ntg`, `wan` (`delta`, `per-path`, `marks`, `reused-from`) and, for the last run only, each sample's `at` and per port `port-id`, `tx-rate`, `rx-rate`, `avg-latency`. It drops `unit`, so no box address is committed. `replay` picks the check by test ID: T15 `check_delay`, T16 `check_loss`, T17 `check_bandwidth`, T18 `check_jitter` or `check_sequence` (duplicate/reorder), T19 `check_change` (second path under `impairment["then"]`), `check_drain` or `check_outage`, T20 `check_preset`, T21 `check_per_stream` (`impairment["routes"]`, in order). It runs `_check_frame_accounting` first for every run without `reused-from`. Build the bench with `WanBench.__new__(WanBench)` and set only `metrics`.

- [ ] **Step 2: Write the tests**

```python
SHEETS = wan_golden.load()
# Recorded by the bench or the traffic engine, not by a check_* method.
NOT_REPLAYED = re.compile(r"avg TX = configured rate|on the Statistics page|: frames (sent|received)$"
                          r"|: run length$|emulator buffer failures|: loss %$")

@pytest.mark.parametrize("sheet", SHEETS, ids=lambda s: s["test"].split("::")[-1])
def test_a_recorded_run_gets_the_same_checks_as_on_the_box(sheet):
    recorded = {c["name"]: c for c in sheet["checks"]}
    replayed = wan_golden.replay(sheet)
    assert replayed == [recorded.get(c["name"]) for c in replayed]

def test_the_replay_covers_every_check_method_and_leaves_out_only_known_ones():
    replayed = [{c["name"] for c in wan_golden.replay(s)} for s in SHEETS]
    assert (len(SHEETS), sum(map(len, replayed))) == (21, 289)
    left = [c["name"] for s, names in zip(SHEETS, replayed) for c in s["checks"] if c["name"] not in names]
    assert [n for n in left if not NOT_REPLAYED.search(n)] == []

@pytest.mark.parametrize("sheet", SHEETS, ids=lambda s: s["test"].split("::")[-1])
def test_missing_measurements_fail_the_checks_instead_of_raising(sheet):   # Review Focus 3
    bare = copy.deepcopy(sheet)
    bare["runs"][-1].update(wan={k: v for k, v in bare["runs"][-1]["wan"].items() if k == "marks"}, samples=[])
    assert [c for c in wan_golden.replay(bare) if c["enforced"] and not c["ok"]]
```

- [ ] **Step 3: Run them**

Run: `.venv/bin/python -m pytest libraries/tests/test_wan_checks_golden.py --confcutdir=libraries -o addopts= -p no:playwright -p no:cacheprovider -p scripts.no_network -q`
Expected: 43 passed. These pin existing behaviour, so prove they can fail: set `LOSS_TOLERANCE_PP = 0.3` in `wan_bench.py`, see T16 and T18 cases fail, and revert.

- [ ] **Step 4: Commit:** `test: replay the December WAN batch through the WAN checks`

### Task 2: Move the checks to `libraries/wan_checks.py`

**Files:**
- Create: `libraries/wan_checks.py`
- Modify: `libraries/wan_bench.py`, `libraries/tests/wan_golden.py`, `libraries/README.md` (module table; "A new kind of impairment … `check_*`")
- Test: `libraries/tests/test_wan_checks_golden.py`

**Interfaces:**
- Produces, in `wan_checks.py`: the tolerance constants; `latency_tolerance_ms`, `frame_tolerance`, `burst_queue_ms`, `loss_tolerance_pp`; `WanRun`; the counter helpers `_combine`, `_sum`, `_add`, `_pct`, `_growth`; and one function per check with `metrics` first: `check_frame_accounting(metrics, run)`, `check_completed(metrics, run)`, `check_delay|check_loss|check_bandwidth|check_jitter|check_drain(metrics, run, baseline, path)`, `check_sequence|check_outage(metrics, run, path)`, `check_change(metrics, run, baseline, before, after)`, `check_preset(metrics, run, baseline, path, frame_bytes=1500)`, `check_per_stream(metrics, run, baseline, routes)`.
- `WanBench.check_*` keep their names and signatures as one-line calls, because the stateful tests use them. `check_verdict`, `_check_ui_latency` and `assert_ok` stay in `wan_bench.py` (they drive the UI or judge the session).

- [ ] **Step 1: Write the failing test** (same file)

```python
def test_the_checks_load_without_playwright():
    code = "import sys, libraries.wan_checks; print('playwright' in sys.modules)"
    out = subprocess.run([sys.executable, "-c", code], cwd=paths.ROOT, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "False"

def test_the_bench_still_offers_what_tests_import_from_it():
    for name in ("WanRun", "MIN_LATENCY_SLACK_MS", "latency_tolerance_ms", "burst_queue_ms", "loss_tolerance_pp", "_growth"):
        assert getattr(wan_bench, name) is getattr(wan_checks, name)
```

- [ ] **Step 2: Run it.** Expected: both fail, `No module named 'libraries.wan_checks'`.
- [ ] **Step 3: Move the code,** docstrings with it, bodies unchanged apart from `self.metrics` → `metrics`. `WanRun.result` is typed under `TYPE_CHECKING`, so `traffic_engine` (and Playwright) isn't imported. Point `wan_golden.replay` at the functions.
- [ ] **Step 4: Run the golden tests, then `make check`.** Expected: 45 passed in the file; `make check` green; `wc -l libraries/wan_bench.py` around 450 (875 today).
- [ ] **Step 5: Commit:** `refactor(wan): the checks are pure functions in wan_checks.py`. Lab check, ask for the T15 run, open the PR.

---

## PR G: the ratchet and T6 (branch `refactor/p4b-t6-selectors`; AREA `t6_network_config`: 8 passed, 4 skipped, 1 failed, the known /25 host count)

### Task 3: Selector counts that can only go down

**Files:**
- Create: `scripts/selector_ratchet.py`, `scripts/reference/selector-counts.txt`, `scripts/tests/test_selector_ratchet.py`
- Modify: `Makefile` (target `selector-ratchet`, added to `check` and `.PHONY`), `scripts/tests/test_makefile.py` (add the target to its list), `CLAUDE.md` (the `make check` line), `README.md`, `libraries/README.md` ("Before you push")

**Interfaces:**
- Produces: `count_selectors(source: str) -> int`; `count_tree(root: Path) -> Dict[str, int]` (every `tests/**/*.py` with a count above 0, repo-relative POSIX paths); `compare(reference: Dict[str, int], counts: Dict[str, int]) -> List[str]`; `main() -> int`. Reference lines are `<count> <path>`, sorted by path.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("line, n", [
    ('page.get_by_role("button", name="Save").click()', 1),
    ('row.locator("td").first.get_by_text("x")', 2),
    ('page.click("#save")', 1),                      # Review Focus 4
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
        "tests/b.py: down to 1, lower its line in scripts/reference/selector-counts.txt to match.",   # Review Focus 5
        "tests/gone.py: down to 0, remove its line from scripts/reference/selector-counts.txt.",
        "tests/new.py: 1 selectors, 0 allowed. Put the new one in libraries/ (CLAUDE.md, Shared library).",
    ]

def test_the_reference_matches_the_tests_today():
    assert compare(read_reference(), count_tree(REPO_ROOT / "tests")) == []
```

- [ ] **Step 2: Run them.** Expected: collection error, no module `scripts.selector_ratchet`.
- [ ] **Step 3: Implement with `ast`.** A call counts when its method is `locator`, `frame_locator`, `get_by_*`, `query_selector`, `query_selector_all` or `wait_for_selector`; when it is `click`, `dblclick`, `hover`, `is_visible`, `inner_text`, `text_content` or `input_value` with a positional argument; or when it is `fill`, `press`, `type` or `select_option` with two or more. (`check` is left out: `RunMetrics.check` has the same name.) Write the reference from `count_tree`.
- [ ] **Step 4: Run them, then `make check`.** Expected: pass; the reference sums to 192.
- [ ] **Step 5: Commit:** `feat(check): test files can only lose selectors`

### Task 4: T6's live selectors into the editor page

**Files:**
- Modify: `libraries/testbed_editor_page.py`, `tests/t6_network_config/test_t6_{encap_dropdown,host_count_math,invalid_ip_mac_no_validation,ip_inc_range}.py`, `scripts/reference/selector-counts.txt`

**Interfaces:**
- Produces, on `TestbedEditorPage`, all returning a locator for `port`'s first host in step 2: `ip_address_field(port)`, `source_mac_field(port)`, `prefix_select(port)` (in the row); `host_count_field(port)` ("Hosts", exact), `ip_step_field(port)` ("IP step per host"), `host_alert(port)`, `tagging_button(port, name)`, `vlan_id_field(port)`, `vlan_priority_select(port)` ("Priority (PCP)"), all in the More panel through `host_details(port)`; and `tagging_options(port) -> List[str]`.
- `set_port_address` and `set_host_count` use the new accessors, so each selector exists once.

- [ ] **Step 1: Remove the four files' lines from the reference; run `python scripts/selector_ratchet.py`.** Expected: FAILED, four lines (7, 5, 4 and 3 selectors, 0 allowed).
- [ ] **Step 2: Add the accessors and use them** in the library and the four tests. Assertions stay word for word; panel text checks stay on `host_details(1)`.
- [ ] **Step 3: Run `make check`.** Expected: green, T6 at 24 (its three skipped files).
- [ ] **Step 4: Commit:** `refactor(t6): the host table's fields come from the editor page`. Lab check, open the PR.

---

## PR H: T7 (branch `refactor/p4c-t7-selectors`; AREA `t7_streams`: 8 passed, 3 skipped)

### Task 5: The protocol-stack dialog into the editor page

**Files:**
- Modify: `libraries/testbed_editor_page.py`, `tests/t7_streams/test_t7_layer_chip_opens_editor.py`, `scripts/reference/selector-counts.txt`

**Interfaces:**
- Produces, on `TestbedEditorPage`: `open_protocol_stack(index: int) -> Locator` (clicks the row's Protocol button, waits for the dialog named `^(Protocol stack of|Edit) stream <index+1>$`); `stack_layers(stack) -> List[str]` (first word of each "Frame layout" button); `stack_layer(stack, summary: str) -> Locator` (the button whose name starts with `summary`); `close_protocol_stack(stack) -> None` (Done, then hidden).

- [ ] **Step 1: Remove the file's line from the reference and run the ratchet.** Expected: FAILED, 6 selectors, 0 allowed.
- [ ] **Step 2: Add the methods and use them.** The test still asserts `["Eth", "IPv4", "UDP", "Payload"]`, `"L2 Ethernet Source A1 · destination B1"` and `"L4 UDP Ports 10000 to 20000"`.
- [ ] **Step 3: Run `make check`.** Expected: green, T7 at 12.
- [ ] **Step 4: Commit:** `refactor(t7): the protocol-stack dialog comes from the editor page`. Lab check, open the PR.

---

## PR I: T4 and T5 (branch `refactor/p4d-t4-t5-selectors`; AREA `t4_testbeds tests/t5_ports`: 12 passed, 3 skipped, 4 failed, the known line-rate finding)

### Task 6: T4's dialogs into the dashboard page

**Files:**
- Modify: `libraries/dashboard_page.py`, `libraries/testbed_editor_page.py` (`EditorBar`), `tests/t4_testbeds/test_t4_{create_validation,delete_testbed,export_import_roundtrip}.py`, `scripts/reference/selector-counts.txt`

**Interfaces:**
- Produces, on `DashboardPage`: `create_submit_button() -> Locator`, `pick_module(module: str) -> None`, `cancel_create() -> None` (waits for the dialog to go); `export_testbed(name: str) -> Download` (the row's "Export config JSON" icon, then "Export anyway"). On `EditorBar`: `delete_testbed() -> None` (Delete, then the confirm's `button.btn-danger`, with today's comment on why a class is needed).
- `create_testbed` uses `pick_module` and `create_submit_button`.

- [ ] **Step 1: Set `test_t4_create_validation.py` to 1 in the reference, remove the lines of the other two, run the ratchet.** Expected: FAILED, three lines (7, 4, 6). The 1 left is the "already exists" message, a one-off assertion; `test_t4_import_malformed_file.py` keeps its 1 for the same reason.
- [ ] **Step 2: Add the methods and use them.** `delete_from_inside_edit` opens the editor with `board.open_editor(NAME)`.
- [ ] **Step 3: Run `make check`.** Expected: green, T4 at 2.
- [ ] **Step 4: Commit:** `refactor(t4): create, export and delete go through the page objects`

### Task 7: T5's network-profile select

**Files:**
- Modify: `libraries/testbed_editor_page.py`, `tests/t5_ports/test_t5_network_profile_dropdown.py`, `scripts/reference/selector-counts.txt`

**Interfaces:**
- Produces, on `TestbedEditorPage`: `selected_network_profile() -> Locator` (`option:checked`), `network_profile_options() -> List[str]`, `save_as_button() -> Locator`; `save_network_profile` and `select_network_profile` use them.

- [ ] **Step 1: Remove the file's line from the reference and run the ratchet.** Expected: FAILED, 4 selectors, 0 allowed.
- [ ] **Step 2: Add the methods and use them.** Both `"None (set up by hand)"` assertions stay.
- [ ] **Step 3: Run `make check`.** Expected: green, T5 at 23 (its three skipped files).
- [ ] **Step 4: Commit:** `refactor(t5): the network-profile select comes from the editor page`. Lab check for both areas, open the PR.

---

## PR J: T1 (branch `refactor/p4e-t1-login`; AREA `t1_auth`: 4 passed)

### Task 8: T1 signs in through `LoginPage`

**Files:**
- Modify: `libraries/dashboard_page.py`, the four `tests/t1_auth/test_t1_*.py`, `scripts/reference/selector-counts.txt`

**Interfaces:**
- Consumes: `LoginPage.open()`, `LoginPage.submit(username, password)`, `LoginPage.sign_in_button`; `settings.NTG_URL`, `NTG_USER`, `NTG_PASS`.
- Produces: `DashboardPage.sign_out() -> None` (Menu, then Sign out).

- [ ] **Step 1: Set `test_t1_invalid_password.py` to 1 (the "Sign-in failed" message), remove the other three lines, run the ratchet.** Expected: FAILED, four lines (6, 4, 3, 3).
- [ ] **Step 2: Replace each file's copy of `_sign_in`, `load_dotenv()` and the three `os.environ` constants** with `LoginPage(page).open()` + `.submit(...)` and `settings`. Contexts keep `base_url=settings.NTG_URL`. Use `submit`, not `login`: `login` returns early on a valid session, which would hide the thing T1 tests.
- [ ] **Step 3: Run `make check`,** and `git grep -n "load_dotenv\|os.environ" tests/t1_auth`. Expected: green, T1 at 1; no matches.
- [ ] **Step 4: Commit:** `refactor(t1): sign in through LoginPage and settings`. Lab check, open the PR.

---

## PR K: one way to configure a testbed (branch `refactor/p4f-editor-steps`; AREA: none, `tests/t0_library` 3 times)

### Task 9: Snapshot both configuration paths

**Files:**
- Create: `libraries/tests/test_editor_steps.py`

**Interfaces:**
- Produces: `RecordingEditor`, which records each action as `(method, *args, kwargs if any)` and whose `stream_rows().count()` is the number of streams added so far. Page objects are built on a `MagicMock` page.

- [ ] **Step 1: Write the snapshots of today's calls**

Same testbed both ways: Ports 1/2 at 1 Gbps, `10.0.0.1/25` with 32 hosts and `10.0.0.2/25`, two UDP streams of 64 B, one TCP stream `"1->2"`.

```python
PORTS = [("open_step", 1), ("set_port_enabled", 1, True), ("set_port_enabled", 2, True),
         ("set_line_rate", 1, 1, "Gbps"), ("set_line_rate", 2, 1, "Gbps"),
         ("set_port_address", 1, "10.0.0.1", 25, {"gateway_ip": None}), ("set_host_count", 1, 32),
         ("set_port_address", 2, "10.0.0.2", 25, {"gateway_ip": None})]
UDP = ("add_stream", "UDP", {"quantity": 2, "name": None})
TCP = ("add_stream", "TCP", {"quantity": 1, "name": None})
SIZES = [("set_stream_frame_size", 0, 64), ("set_stream_frame_size", 1, 64)]
ONE_WAY = ("set_stream_direction", 2, "1->2")

def test_the_engine_configures_a_spec():
    assert engine_calls(SPEC) == PORTS + [UDP, TCP, *SIZES, ONE_WAY, ("set_ramp", 2, 20, 2)]

def test_the_facade_configures_the_same_testbed():
    assert facade_calls() == PORTS + [("open_step", 3), UDP, *SIZES, TCP, ONE_WAY, ("set_duration", 10)]

def test_a_second_stream_config_leaves_the_first_streams_alone():
    # stream_config(UDP 64 B), then stream_config(TCP 1500 B): the size goes to row 1, not row 0
    assert facade_calls_twice()[-1] == ("set_stream_frame_size", 1, 1500)

@pytest.mark.parametrize("bad", ["10.9.9.9"])
def test_a_destination_that_is_no_ports_ip_is_refused_before_any_address_is_typed(bad):
    # Port 1's destination is `bad`; facade_error / engine_error return (exception type, calls made)
    assert facade_error(bad) == (ValueError, []) and engine_error(bad)[0] is AssertionError
    assert "set_port_address" not in [call[0] for call in engine_error(bad)[1]]
```

- [ ] **Step 2: Run them.** Expected: pass (they pin today). If a sequence differs from the lists above, the code is right: correct the list and note it in the ledger.
- [ ] **Step 3: Commit:** `test: snapshot the editor calls of both configuration paths`

### Task 10: The facade calls the engine's steps

**Files:**
- Modify: `libraries/traffic_engine.py`, `libraries/create_TE_testbed_page.py`, `libraries/README.md`
- Test: `libraries/tests/test_editor_steps.py`

**Interfaces:**
- Produces, on `TrafficEngine`: `enable_ports(ports: Iterable[int])`, `set_line_rates(ports: Dict[int, PortSpec])`, `set_addresses(ports: Dict[int, PortSpec])`, `add_streams(streams: List[StreamSpec], frame_size: int = None)`, `set_run_length(duration_s: int = None, ramp: Tuple[int, int, int] = None)`, all `-> None`. `configure(spec)` is those five calls.
- `CreateTestbedPage` keeps its five method names and arguments, builds `PortSpec`/`StreamSpec` from them and calls the steps; its `editor` is the engine's.

- [ ] **Step 1: Change the snapshots to the merged result.** Both paths end `PORTS + [("open_step", 3), UDP, TCP, *SIZES, ONE_WAY, <run length>]`. That is the engine's order, which the 31-run December batch used on 5.0.35. Two accepted differences: the engine opens step 3 explicitly (`add_stream` already did), and the facade sets sizes after all adds. Run. Expected: two failures.
- [ ] **Step 2: Write the five steps and call them from both.** `add_streams` opens step 3 and starts at the current row count, so a second `stream_config` still leaves earlier rows alone.
- [ ] **Step 3: Run the file, then `make check`.** Expected: pass; green.
- [ ] **Step 4: Commit:** `refactor: CreateTestbedPage configures through the traffic engine's steps`
- [ ] **Step 5: Behaviour change, test first.** Both paths raise `ValueError` (the facade's message) for a destination that isn't *another* port's IP; the port's own IP counts as bad too, which the facade accepts today. Change the parametrize list to `["10.9.9.9", "10.0.0.1"]` (Port 1's own) and expect `ValueError` from both; see it fail; fix `set_addresses`.
- [ ] **Step 6: Commit:** `fix: a stream destination must be another port's IP, ValueError either way`. Lab check, ask for the T10 run, open the PR.

---

## PR L: the T3 teardown (branch `refactor/p4g-t3-teardown`; no hardware-free tests in the area)

### Task 11: Teardown releases only what the test reserved

Today the fixture (copied into three files) clicks any visible Release button on its port. The suite's login is shared, so that can be a colleague's reservation (invariant 3).

**Files:**
- Create: `tests/t3_port_management/conftest.py`, `libraries/tests/test_hand_reservation.py`
- Modify: `libraries/dashboard_page.py`, `libraries/port_ownership.py`, `tests/t3_port_management/test_t3_{release_port,reserve_port,reserve_conflict_same_account}.py`, `scripts/reference/selector-counts.txt`

**Interfaces:**
- Produces: `port_ownership.reserved_by_hand(rows: List[dict], port: int) -> bool` (reserved, and no `test-name`); `DashboardPage.hand_reserved: Set[int]`, added to by `reserve_port` right after its click succeeds and taken from by `release_port`; `DashboardPage.release_hand_reserved() -> None`; T3 fixtures `board` and `free_port` (same skip message, teardown `board.release_hand_reserved()`).

- [ ] **Step 1: Write the failing tests** (`MagicMock` page, `dashboard_page.expect` and `NtgApi.ports` patched; `released` is the list of ports whose Release was clicked)

```python
def test_a_port_this_test_reserved_is_released():
    board.reserve_port(1); rows = [plain(1)]
    board.release_hand_reserved(); assert released == [1]

def test_a_port_already_released_and_taken_by_someone_else_is_left_alone():   # Review Focus 1
    board.reserve_port(1); board.release_port(1); released.clear(); rows = [plain(1)]
    board.release_hand_reserved(); assert released == []

def test_a_port_a_testbed_holds_by_now_is_left_alone():
    board.reserve_port(1); rows = [{**plain(1), "test-name": "TE-02"}]
    board.release_hand_reserved(); assert released == []

def test_a_reserve_click_that_never_landed_is_not_ours():
    # Reserve's click raises TimeoutError: someone else got the port first
    with pytest.raises(TimeoutError): board.reserve_port(1)
    assert board.hand_reserved == set()
```

- [ ] **Step 2: Run them.** Expected: fail, `DashboardPage` has no `hand_reserved` / `release_hand_reserved`.
- [ ] **Step 3: Implement, and move the fixture to the T3 `conftest.py`.** The three tests take `board` instead of building one, so the teardown sees what they reserved.
- [ ] **Step 4: Lower the reference (T3 8 → 5) and run `make check`.** Expected: green, 400 test IDs.
- [ ] **Step 5: Commit:** `fix(t3): teardown releases only the port this test reserved`
- [ ] **Step 6: Ask Logan, then run the three reservation tests 3 times** (`-m stateful`, naming the three files; not `test_t3_reserved_by_test_name_while_active.py`, which sends traffic). Expected: 3 passed each time, and the port Unreserved afterwards (`DashboardPage.port_holders((1, 2))` is `{}`). Check in the first run that a hand reservation really has an empty `test-name` in `NtgApi.ports()`; if it doesn't, stop. `tests/t0_library` 3 times, open the PR.

---

## PR M: the pytest hooks (branch `refactor/p4h-hooks`; AREA `t7_streams`: 8 passed, 3 skipped)

### Task 12: Pin the hooks with a pytester suite

**Files:**
- Create: `scripts/tests/test_pytest_hooks.py` (`pytest_plugins = ("pytester",)`)

**Interfaces:**
- Produces: a `project` fixture: a temporary folder whose `conftest.py` loads the hooks' source module (today the root `conftest.py`, by path), copies its `pytest_*` functions, replaces `collect_run.collect` and `build_report.build` with recorders and the module's `LabLock` with one on a temporary file. Runs are subprocesses with `PYTHONPATH` = the repo, `NETROPY_URL=http://127.0.0.1:9`, dummy credentials and `-p scripts.no_network`, so nothing reaches a box or `results/`.

- [ ] **Step 1: Write one test per behaviour**

| Test | Asserts |
|---|---|
| `test_a_test_without_a_safety_marker_stops_the_run` | exit 4; "needs exactly one of hardware_free / stateful (has: none)" |
| `test_a_traffic_test_under_the_default_markers_says_how_to_run_it` | `-m "hardware_free and not quarantine"` on a stateful test: exit 5, `DEFAULT_HINT` printed |
| `test_busy_or_missing_ports_skip` | `PortsBusyError` and `PortsMissingError`: 2 skipped, exit 0 |
| `test_a_system_failure_is_tagged_in_the_junit_file` | `SystemBadStateError`: 1 failed, junit property `failure_kind` = `system` |
| `test_fixtures_can_see_whether_the_test_failed` | in teardown `request.node.rep_call.failed` is `False` after a pass, `True` after a failure |
| `test_a_stop_request_starts_no_test_but_tears_down` | stop file created by the first test: the second never runs, exit 2, the session fixture's teardown ran |
| `test_a_second_run_is_refused` | lock held by this process: exit 3, `BUSY_PREFIX` and our pid printed, no test ran, nothing collected |
| `test_listing_tests_needs_no_lock_and_writes_no_history` | `--collect-only` with the lock held: exit 0, nothing collected |
| `test_history_is_written_after_the_junit_file_and_before_the_lock_is_given_back` | the recorder sees `junit.xml` on disk, the `-m` value, and the lock still held |
| `test_a_reporting_failure_never_changes_the_result` | `collect` raises: exit 0, the WARNING printed, the lock free afterwards |

- [ ] **Step 2: Run the file.** Expected: 10 passed. Prove they can fail: remove the `finally` release and the `trylast=True` from `pytest_sessionfinish` in turn, see the last two tests fail, and revert.
- [ ] **Step 3: Check nothing leaked:** `git status --short results/` prints nothing, and `make check` stays under 2 minutes.
- [ ] **Step 4: Commit:** `test: pin the suite's pytest hooks with pytester`

### Task 13: Move the hooks

**Files:**
- Create: `scripts/pytest_hooks.py`, `tests/conftest.py`
- Modify: `conftest.py` (hooks out, fixtures stay), `scripts/tests/test_pytest_hooks.py` (source module), comments and docs that say the root `conftest.py` has the hooks: `libraries/lab_lock.py`, `libraries/errors.py`, `libraries/stop_request.py`, `libraries/README.md`, `scripts/collect_run.py`, `scripts/build_report.py`, `scripts/safety_markers.py`, `webapp/runner.py`, `Makefile`, `CLAUDE.md`

**Interfaces:**
- Produces: `scripts/pytest_hooks.py` with the eight hooks, `_LAB_LOCK` and the two module lists; it reads no environment variable at import. `tests/conftest.py` only imports the eight names. pytest calls session hooks from `tests/conftest.py` for a bare `pytest`, a path, a test ID, `.`, `-k`, `--collect-only`, and from another folder (checked 2026-12-24 on 8.4.2).

- [ ] **Step 1: Write the failing tests** (same file)

```python
HOOKS = {"pytest_collection_modifyitems", "pytest_deselected", "pytest_collection_finish", "pytest_terminal_summary",
         "pytest_runtest_setup", "pytest_runtest_makereport", "pytest_sessionstart", "pytest_sessionfinish"}

def test_each_hook_is_registered_exactly_once():   # Review Focus 2
    assert hook_names(REPO_ROOT / "conftest.py") == set()          # ast: functions and imported names
    assert hook_names(REPO_ROOT / "tests" / "conftest.py") == HOOKS
```

Also switch the `project` fixture's source module to `scripts.pytest_hooks`. Run. Expected: all fail, no such module.

- [ ] **Step 2: Move the code unchanged, with its comments.** Run the file, then `make check`. Expected: 11 passed; green; 400 test IDs.
- [ ] **Step 3: Commit:** `refactor: the pytest hooks live in scripts/pytest_hooks.py`
- [ ] **Step 4: Lab check.** While one T7 run is going, start a second `pytest tests/t7_streams`: it must exit 3 naming the first. Each run must add one file to `results/history`. Open the PR.

---

## After PR M

- Update the spec's status line and `CLAUDE.md` where it still describes something this plan changed. Delete the plan workspaces under `.superpowers/sdd/`.
- On the next NTG build, count the hardware-free test files that needed a change (spec target: 3 or fewer).
- Open for Travis: retire or re-target the 14 tests skipped as `removed_in_5014` (the spec's 27 counts every line that names the marker). Retiring them takes 82 selectors out of the reference.
