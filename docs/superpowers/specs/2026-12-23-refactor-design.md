# Refactor of netropy-ui-tests: design

Date: 2026-12-23. Owner: Logan. Prepared from a five-member council review
(Architect, Craftsman, Skeptic, Strategist, Operator; positions in
`.claude/council/sessions/refactor-codebase-20261219-1824/`).

Status, 2026-12-26: done. All four phases are merged to `main`, in 13 PRs (#4 to
#16). On NTG 5.0.35 the three T3 reservation tests passed three times in a row,
one T10 traffic run passed, and the full hardware-free suite on the merged
`main` gave the same result for every test as the last full run (at #7): 121
passed, 15 skipped, 5 known failures (four T5 line-rate checks, T6's /25 host
count). Still to measure on the next NTG build: how many hardware-free test
files need a change (target: 3 or fewer).

## Intent and why

Make the suite cleaner and dependable enough to run unattended later, with the
existing stack (Python, pytest, Playwright, FastAPI). The recurring cost is not
style: it is each new NTG build. The 5.0.34 adaptation touched 21 test files
and 8 library files, although the project rule is "fix a UI change once, in
`libraries/`". Everything below either cuts that per-build cost, or makes it
safe to change the code at all (today about 60% of it can only be checked on
the lab, and nothing runs automatically).

**Success looks like:**
- adapting to the next NTG build touches 3 test files or fewer;
- one `make check` runs everything that can be checked without the lab, on
  every push, in under 2 minutes, never touching a lab box or `results/`;
- the known security holes are closed.

## Decisions already made (Logan, 2026-12-19)

- Do the offline-checkable parts first. Page objects and UI tests change only
  with the lab reachable, each step verified by `pytest tests/t0_library` 3x.
  (The VPN works again as of 2026-12-23, so the lab phase can start once the
  offline phases land.)
- This repo is the single source of truth; restructure freely. Logan tells
  Abdul.
- Scope is the council's call. Mostly Logan maintains it for now: handoff docs
  can wait.

Decided 2026-12-23, after the builder check:
- **WAN license: plan for it to lapse on 2027-01-02.** The WAN batch runs
  before any refactor phase that touches the stateful path, and afterwards the
  WAN tests must skip cleanly with a reason instead of failing.
- **WAN batch = T15-T21 plus about 10 T22 cases** (UDP/TCP/HTTP at 64 and 1500 B,
  clean and 10 ms), on today's code plus the 5.0.35 library fix. Logan's answer
  is his OK for these runs (about 2-3 hours of traffic, one runner at a time).
- **Branching: merge PR #3, then each phase is its own small PR off `main`.**

## Goals

1. Close three security holes, each in its own commit with its own test.
2. A hermetic safety net: pinned dependencies, `make check`, thin GitHub CI.
3. Remove dead code and stale docs.
4. Fix the structural seams that can be fixed and tested offline: one place
   for paths, one schema and loader for run history, port-ownership logic
   testable without the box, the API clients and run-metrics inside
   `libraries/`.
5. On the lab: bring the library up to NTG 5.0.35, then move selectors out of
   test files into the library, one area at a time.

## Non-goals

- No repo-wide `ruff format` (it would rewrite 158 of 189 files).
- No merging of the three ways to build a testbed (step-by-step facade,
  `traffic_engine` + `TestbedSpec`, `wan_bench`). They are three entry points
  onto one engine; this gets documented, not rewritten.
- No renaming of `libraries/`, `scripts/`, test files or test folders.
- No strict typing, coverage targets, dependency-injection framework or
  Docker.
- No decision on the 27 `removed_in_5014` skips (a test-plan call for Travis).
- No Python upgrade in this work (it gets its own PR later).

## Anti-goals (a failure even if everything "works")

- A refactor that changes any of the 404 test IDs: the run history keys
  flaky and stability data on them.
- A unit-test run that logs into a lab box, writes `results/history`, or wipes
  `results/artifacts`.
- Mixing a behaviour change, a dependency bump or a security fix into a
  cleanup commit.
- Spending the WAN license window (ends 2027-01-02) debugging the refactor.

## Constraints and invariants (must not change behaviour)

Each has a test before the code around it moves.

1. **Environment precedence.** Picking a box on the dashboard works because
   python-dotenv never overrides a variable that is already set, even to an
   empty string; `WAN_EMULATOR_URL=""` means "no emulator". `.env` is found from
   the repo root. (A rewrite here caused the 2026-11-02 100%-loss incident.)
2. **Dashboard login.** Auth and the "no 0.0.0.0 without credentials" refusal
   must hold however the app is started.
3. **Port ownership** comes from the Controller's `test-name` on each check,
   never `mine` and never a visible button; nothing is released or deleted
   unless the suite created it.
4. **Teardown order.** `TrafficEngine` cleans up in reverse; the emulator's
   make-idle / restore / routed-teardown sequences keep their order; the
   borrowed-engine lease file stays at `results/wan-engine-borrowed.json`.
5. **Stop.** The stop file is passed by env, checked before each test and in
   long waits; 300 s grace, then a forced kill.
6. **Run history.** The `pytest_sessionfinish` hook runs after junit, returns
   on collect-only and never fails a run; the history JSON format stays
   readable by every reader.
7. **Exceptions.** `SystemBadStateError` is an `AssertionError`;
   `PortsMissingError` is a `PortsBusyError` and becomes a skip.
8. **Waits that work around product quirks** (3 s emulator save, 6 s health
   poll, 15 s lost-run check, 30 s link settle) stay, tagged `# quirk:`.
9. **NtgApi stays read-only**, and never polls live `/stats` on a stopped test.
10. **Markers.** Every test has exactly one of `hardware_free` / `stateful`;
    never "Reset All".

## Approaches considered

| | Approach | Trade-off | Verdict |
|---|---|---|---|
| A | **Layered rebuild**: new packages (`libraries/core|clients`, `reporting/`, `unit/`), frozen settings object, cached API client, conftest split now | Cleanest end state, but a large diff that mostly can't be verified offline; renames hurt the coming Bitbucket move; the settings rewrite threatens invariant 1 | Rejected; the Architect withdrew it in round 2 |
| B | **Safety net first, then seams, then the lab** (below) | Each step small and verifiable; keeps names and test IDs; the payoff (fewer test files per build) arrives in the lab phase | **Chosen** |
| C | **Minimal**: pin dependencies and add a check command only | Cheapest, but leaves the security holes and the per-build cost | Rejected |

Scope was left to the council; B is the council's converged pick.

## The design

### Phase 0: baseline (no code change)
- Tag `pre-refactor-2026-12-23` on the current branch tip.
- Record the 404 collected test IDs, webapp tests (214) and scripts tests (7)
  as the reference.
- 5.0.35 hardware-free baseline, 3 runs (running now; first run shows 4
  library self-test failures, all in Network Configuration).

### Phase 1a: security fixes and two traps (each its own commit, test first)
1. **Dashboard login outside `__main__`**: one `create_app()` that applies auth
   and refuses a non-loopback host without credentials; test it.
2. **Typed values out of trace summaries**: redact `value` from fill/type
   actions before anything reaches `netropy-ui-findings.md` or the Claude API;
   test with a made-up trace containing a password fill.
3. **SMTP with certificate checks**: `starttls(context=ssl.create_default_context())`;
   test with a fake SMTP.
4. **A bare `pytest` runs traffic tests today**: default to
   `-m "hardware_free and not quarantine"`; an explicit `-m` still overrides.
   Plus a collection check that every test has exactly one safety marker.
5. **Unit tests log into .135**: `collect_run.build_summary` takes the NTG
   version as a parameter instead of signing in.

### Phase 1b: tooling and CI
- `pyproject.toml` holds tool settings (no package move, no editable install).
- Dependencies pinned in `constraints.txt` from the working `.venv`;
  `scripts/setup.sh` installs with it.
- ruff, rule set F, E9, B, I (line length 110, target py39; no UP rules until
  the Python upgrade). Today it finds 8 issues.
- mypy, advisory only, on the pure modules.
- `make check` = ruff + unit suites + collect guard. Each unit suite runs as its
  own invocation that cannot see the Playwright conftest (`--confcutdir`,
  `-o addopts=`, `-p no:playwright`), with a socket guard allowing only
  loopback. The collect guard diffs the 404 IDs against a committed list and
  fails if `results/` changed.
- A ~25-line GitHub Actions workflow: Python 3.9, pinned install, `make check`.
  No `.env`, no secrets, no browser, no lab.

### Phase 1c: dead code
- Delete the unused `conftest.py` wrappers, **keeping `wait_for_testbeds_loaded`**
  (the `dashboard` fixture uses it); ruff F821 must pass and IDs must match.
- Delete `tests/t10_t12_lifecycle/_codegen_recording.py` (43 of the 240 raw
  selectors in tests), the empty `tests/wizard/`, unused imports, and the
  outdated `instruction.txt`.
- Document the three testbed-building entry points in `libraries/README.md`.

### Phase 2: lab, no refactor (runs first, right after Phase 0)
Because the WAN license may lapse on 2027-01-02, this phase comes before
Phases 1a-1c, on the `pre-refactor` code.
- Fix the library for NTG 5.0.35 (the baseline failures), t0 3x.
- The WAN batch (T15-T21 plus ~10 T22 cases), approved by Logan on 2026-12-23.
- A clean skip for WAN tests when the emulator's license has lapsed (pre-flight
  reads it and skips with the reason), so they don't fail every run and spoil
  the flaky and stability data.

### Phase 3: offline seams (each with its tests first)
1. **One paths module** next to `libraries/settings.py`; values byte-identical.
2. **Settings stays module constants**: same `load_dotenv(ROOT/.env,
   override=False)`, same empty-string handling; a subprocess test matrix pins
   invariant 1. The webapp keeps its own defaults, with an equality test
   against `settings` (importing `settings` there would leak `.env` into child
   runs).
3. **API clients and run-metrics move into `libraries/`** under their current
   names; the root files become re-export shims. Run-metrics' output folder is
   rebuilt from the repo root, with a test (otherwise per-second files land in
   a folder git doesn't ignore).
4. **Port ownership as a pure function** (`held_by_others(rows, ports,
   own_testbed)`) with table tests: ownership by `test-name`, `mine` still
   counts as busy, missing port raises. `DashboardPage.port_holders` calls it.
   No cached client.
5. **Run-history schema**: `scripts/history.py` with the record shape, a
   schema version (old files count as v1) and one loader used by
   `build_report`, `excel_report`, `report_text` and the webapp. A contract test
   loads all committed history files; the HTML and xlsx outputs are diffed
   before and after.
6. **Lab lock**: a file lock taken when a pytest run starts (not on
   collect-only), so a dashboard run and a terminal run can't overlap on the
   box. Tested with two subprocesses.

### Phase 4: lab-gated (one area per PR, t0 + that area 3x each)
- Move selectors out of the **hardware-free** tests in order of how often they
  change times how many they hold: t6, t7, t8, t4/t5, t1. A committed
  per-file selector count that may only go down. Stateful test files (T3, T10,
  T14, T23) change only when touched for another reason, and each check run on
  them needs Logan's explicit OK; the ratchet holds their count where it is.
  The success metric counts hardware-free test files.
- After the WAN batch: split the pure WAN checks out of `wan_bench.py`
  (golden master from recorded runs first).
- Merge the two editor-configuration paths (the facade calls the engine's
  steps), with call-sequence snapshots first.
- Fix the T3 release-port teardown (releases any visible Release button).
- Move the conftest hooks into `scripts/pytest_hooks.py`, imported by a
  `tests/conftest.py`, after a pytester suite pins them.

### Later, each on its own trigger
Python 3.12 (own PR); split `webapp/app.py` inside the summary-page feature;
a Bitbucket pipeline (~20 lines, same `make` targets); results/state folder
overrides and artifact pruning when an unattended lab server exists.

## Ordering notes (builder's calls)

- If Abdul announces a date for the shared Bitbucket repo, Phase 3.3 (clients
  and run-metrics into `libraries/`) moves forward so the import gets the new
  layout. Logan confirms with Abdul that this repo is the one to import.
- The summary-page work with Abdul is not part of this refactor. If it starts,
  Phase 3.5 (history schema and loader) lands first, since both touch the same
  readers.
- If GitHub Actions isn't allowed on the repo, a local pre-push hook runs
  `make check` instead.
- The collect guard runs with dummy loopback `NETROPY_*` values, since the root
  conftest reads them at import.

## Left to the builder

Exact file names inside the phases above; test names; the order of commits
within a phase; how the collect guard stores the reference ID list; the exact
mypy module list.
