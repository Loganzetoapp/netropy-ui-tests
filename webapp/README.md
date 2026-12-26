# Netropy Test Dashboard

A local, browser-based dashboard for browsing and running this repo's
Playwright tests — no terminal, no pytest/Playwright knowledge needed.

## Run it

First time on this machine? `make setup` (see the root `README.md`) —
creates a `.venv`, installs dependencies, downloads the Chromium browser,
and creates `.env` for you to fill in with real lab-box credentials.

Then:

    make run-dashboard

(or `python -m webapp.app` from the repo root — not `python webapp/app.py`
directly, see the comment in `app.py`.) Then open the URL it prints
(`http://127.0.0.1:8765/`).

## What it does

- **Tests** tab: one card per `tests/` area, in T-number order (the same
  grid as Overview). Each card shows what the area covers (its folder's
  `__init__.py` docstring), how many tests are safe vs generate traffic,
  whether they use the WAN emulator, and each test's last result as a dot.
  Click a card for that area's list (`#tests/<area>`, linkable): each test's
  own docstring, parameter count, last result with its run code, and Run
  (prompts for a repeat count; a `stateful` test warns it generates real
  traffic before starting). The search box and the filter chips (Safe,
  Generates traffic, WAN emulator, Failing, Never run) search every area at
  once. Ticked tests stay ticked across areas, so "Run selected" can mix them.
  A parametrized test has a **Cases** button: it lists every case pytest
  collects (`UDP-1500B-1host`, `all-1500-32host`, ...; `webapp/cases.py`,
  `--collect-only`, which records nothing and never touches the box), each
  with its own last result. Filter them like `-k` ("UDP 1500B 1host", or
  "UDP-1500B or HTTP-1500B"), tick the ones you want ("Select shown" ticks
  every case the filter shows) and "Run selected" runs just those, one
  after another. Run on the test itself still runs every case, with 10
  minutes allowed per case, and reports the worst one.
- **Results** tab: every run, from the dashboard *and* the command line,
  newest first under day headings with full dates. The newest run is open
  with its tests (anything that didn't pass first, with the first line of
  its reason; a skip says why it didn't run); older runs are collapsed and
  load their tests when opened. Search by run code, date, box, marker or a
  test that didn't pass. Read from `results/history/` (the same files the
  CLI suite and `results/index.html` use), so it survives restarts.
- **Findings** tab: `netropy-ui-findings.md`, rendered in the browser —
  no need to open the file in an editor to see what's been found.
- **← Back** (left of the page tabs) steps back to the page you came from, like the
  browser's Back button, which also works now that every page has its own address
  (`#overview`, `#tests/<area>`, `#results`, `#findings`, `#run/<code>`, `#area/<id>`).
  On a page opened from a link it goes to that page's parent (a run → Results).
- **Target box** (Run dialog): which NTG a run goes to. "From .env" (the
  default) uses `.env` as it is; the saved boxes are managed right there with
  **Manage boxes…** (add, edit, delete; stored in `webapp/targets.json`, no
  code change); "Custom…" takes any address for one run. A saved box can carry
  its WAN emulator: emulator IP, engine, and the two NTG ports cabled through
  it. A run against a box gets that pairing as `WAN_EMULATOR_URL` /
  `WAN_ENGINE` / `WAN_NTG_PORTS`; a box without an emulator, or a custom
  address, runs WAN tests with none, so they skip instead of driving an
  emulator cabled to a different NTG. The note under the list says which
  emulator WAN tests will use.
- Exactly one test runs at a time, globally, enforced server-side.
- **Stop**: while anything runs, a bar under the page tabs says what (on every
  page, and in every browser tab, even one opened after the run started) with
  a **Stop** button. Stop is clean: no further test, case or repeat starts, and
  the one running stops at its next safe point (before its next test, or
  while waiting for its NTG run to be saved) and then does its normal cleanup:
  testbed stopped and deleted, emulator path removed, a borrowed engine
  handed back. It's a stop file the runner hands pytest
  (`NETROPY_STOP_FILE`, `libraries/stop_request.py`), not Ctrl-C: Ctrl-C lands
  inside a Playwright call and the cleanup then hangs. Once stopping,
  **Force stop** appears: it kills pytest and its browser at once and skips
  the cleanup (check the NTG and the emulator afterwards). A clean stop that
  takes over 5 minutes is forced automatically.

## Sharing the dashboard

By default this only listens on your own machine (`127.0.0.1`) with no
login — nothing to configure, same as always.

To let other people on the network use it too (one person runs it, everyone
else opens it in their browser), set in `.env`:

    WEBAPP_HOST=0.0.0.0
    WEBAPP_USER=some-shared-username
    WEBAPP_PASSWORD=some-shared-password

then `make run-dashboard` again. It prints the URL to share (your machine's
LAN address). Every visitor's browser will prompt for that username/password
once and remember it.

**Both `WEBAPP_USER` and `WEBAPP_PASSWORD` are required whenever `WEBAPP_HOST`
isn't localhost — the server refuses to start otherwise.** This dashboard can
trigger real traffic on the lab hardware; opening it to the network with no
login would let anyone who can reach the machine do that. The one-test-at-a-
time rule is enforced server-side regardless of how many people are looking
at it, same as running it solo.

### Running it unattended (e.g. a dedicated Ubuntu box)

`make run-dashboard` is a foreground process — fine for sharing with one
other person while you're at your desk, not something to rely on for a
machine other people reach remotely whenever they want. `deploy/netropy-
dashboard.service` is a systemd unit that runs it as a real background
service instead: starts on boot, restarts automatically if it ever
crashes, logs go to `journalctl -u netropy-dashboard` (rotated
automatically). See the comments at the top of that file for the
install steps — it's a few `sudo systemctl` commands after one manual
edit (the deploy user and repo path for that machine).

## Failure review

Every dashboard-triggered test failure gets its evidence captured
automatically — a summary extracted from its Playwright trace (action
sequence, JS/console errors, any non-2xx network responses) plus the
failure screenshot. What happens with that evidence depends on whether
`ANTHROPIC_API_KEY` is set in `.env`:

**Unset (default) — free pending-review queue.** The evidence is logged
straight into `netropy-ui-findings.md`, under "Dashboard failures —
pending review" — timestamped, with links to the screenshot/trace. No
API key, no cost, no extra setup, always on. These entries are raw
evidence, not yet reviewed — to actually review one, ask Claude in a
Claude Code session in this repo: it reads the trace/screenshot the same
way it would if you handed it the file directly, then either promotes a
real one into "Confirmed product issues" above (with what makes it
confirmed) or notes why it isn't (test/selector issue, inconclusive,
etc.), and marks the entry reviewed.

**Set — automatic review, no session required.** The same evidence is
sent directly to Claude (Haiku 4.5 — a few cents a day at typical failure
volume), and the resulting evidence-grounded finding is appended straight
to `netropy-ui-findings.md` under "Dashboard failure reviews (automatic)"
— nobody has to be around interactively reviewing a queue for findings to
show up. This is what makes an unattended, remote-hosted dashboard
usable without a human/Claude session babysitting it. These are still
single-run automated reads, kept in their own section rather than mixed
into the manually-reproduced "Confirmed product issues" section — worth
a glance before fully trusting one, same as any single-run read. If the
API call itself fails (bad key, network error, rate limit), that
iteration falls back to the free pending-review queue automatically
rather than losing the evidence.

The **Findings** tab in the dashboard is the easiest way to see either
mode's output without opening the file in an editor.

## Design

See `DESIGN.md` for the color/type/component tokens this UI is built
from (matched to the real Netropy Traffic Generator UI, not invented).

## Backend tests

    make unit

This runs these tests and the other unit suites the way CI does. Don't run
them with a plain `pytest webapp/tests`: `pytest.ini` is set up for the
real Playwright suite, so its default markers select none of them, and
with other markers the run can delete `results/artifacts`.
