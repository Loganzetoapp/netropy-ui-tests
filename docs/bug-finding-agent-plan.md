# Automated bug-finding: plan

Status: **planned, not started** (written 2026-11-10). Nothing here is built yet.

## Goal

Find Netropy bugs that the scripted suite doesn't look for, with little human time per
bug, on the dedicated test box. Output is a short, reproducible bug report and an xfail
regression test, never an unreviewed claim.

## What the suite already taught us

The bugs were found by checking a rule, not by clicking more. Each confirmed finding in
`netropy-ui-findings.md` generalizes into a check a machine can run:

| Finding | General check |
|---|---|
| 15-char testbed name made activation 502 permanently | Probe every text field at 0, 1, limit−1, limit, limit+1, then try the next action |
| Declared numeric bounds not enforced | Read `min`/`max` from the page, submit values just outside. Accepted = bug |
| No IP/MAC validation | Feed malformed values for each field's type |
| Frame smaller than header silently loses the run | Combine fields that depend on each other. "Pass" with 0 frames = bug |
| "Copy UID" does nothing | Every clickable control must change the page, clipboard, network or URL |
| Backend write during a run interrupts it | Mix edits into a live run. The run must keep going |
| Double-click Start race; restart after Stop | Repeat or reorder actions quickly |
| The NTG says pass with no criteria set | Don't trust the product's verdict; require frames sent and received > 0 |
| Port links drop after activation | Run the `unit_health` checks after every step |

## What outside research says (2026-11-10)

- Language-model testing agents find real bugs, but published results are small, and
  **false positives are the main problem**: the model reports bugs that don't exist,
  steps it never ran, or bugs read from screenshots taken before the page finished
  loading ([2412.08581](https://arxiv.org/pdf/2412.08581),
  [2407.19053](https://web3.arxiv.org/abs/2407.19053?context=cs)).
- The approaches with the fewest false positives don't trust the model's judgment.
  WebTestPilot turns page elements into named variables and checks them in code
  ([2602.11724](https://arxiv.org/abs/2602.11724)). ANDROB2O has the model write
  assertions instead of give verdicts
  ([ASE 2025](https://ojcchar.github.io/files/40-ase25-br-oracles.pdf)). Using several
  specialized agents reached about 1% false positives
  ([SQJ26](https://perso.limos.fr/~sesalva/publication/sqj26/)).
- A security case study: an agent found 8 of 12 known vulnerabilities, versus a
  conventional scanner ([MDPI](https://www.mdpi.com/2079-9292/15/20/4768)).
- Practitioner sources call exploring agents "demo-grade" on their own and say they
  need human triage ([buildbetter](https://blog.buildbetter.ai/best-ai-qa-agents-2026/),
  [sdet.qa](https://sdet.qa/blog/autonomous-exploratory-testing-multimodal-llm-2026/)).
- Hypothesis `RuleBasedStateMachine` gives random action sequences, preconditions and
  automatic shrinking to the shortest repro
  ([docs](https://hypothesis.readthedocs.io/en/latest/stateful.html)). There's no
  published Playwright example, so resetting browser state between examples is ours
  to design.

**Takeaway:** use Claude to choose what to test and to sort failures, but let only
deterministic code decide that something is a bug. A finding counts only when a pytest
probe fails 3 times in a row (the existing CLAUDE.md rule).

## Chosen design: hybrid

1. **Checks** (deterministic): run after every library action. Generic: console
   errors, 4xx/5xx responses, dead clicks, accessibility (axe) violations,
   export/import roundtrip, values surviving a reload. Netropy-specific: host-count and
   rate maths, saved run record, frames > 0, unit health and links.
2. **Volume explorer** (deterministic): Hypothesis state machine whose rules are
   `libraries/` methods. It covers input bounds, field combinations and action
   orderings, including timing races.
3. **Claude agent**: each night it picks an area, reads the findings, test plan and
   library API, writes hypotheses as pytest probes, runs them and sorts the failures
   (product bug, broken selector or hardware hiccup). It writes draft findings for a
   person to review.
4. **Coverage/learning layer (last, optional)**: fingerprint UI states, keep a corpus of
   sequences that reached new states or broke a check, and give areas that produce bugs
   more of each night's runs.

## Where it runs

The box is on a private lab address, which Anthropic's cloud sandbox can't reach. Don't
expose the box to the internet to work around that.

1. **Prototype locally:** Claude Agent SDK, or a scheduled Claude Code run, on a lab
   machine that can reach the box.
2. **Production:** Claude Managed Agents with a **self-hosted sandbox**. A worker in the
   lab connects out to Anthropic, so no firewall changes are needed. Credentials stay in
   the lab. Use a scheduled deployment for nightly runs and a per-session spending cap.
   Note: memory stores don't work with self-hosted sandboxes in the Console form; use the
   API if needed
   ([self-hosted docs](https://platform.claude.com/docs/en/managed-agents/self-hosted-sandboxes),
   [scheduled deployments](https://platform.claude.com/docs/en/managed-agents/scheduled-deployments)).

## Phases

| # | Work | Size | How we'll know it worked |
|---|---|---|---|
| 1 | Checks in `libraries/` + fixtures, run in every existing test | 1–2 days | hw_free still passes 3×; `t0_library` self-tests for each check |
| 2 | Hardware-free sweep: bounds, types, dead clicks on the testbed editor | 2–3 days | **Rediscovers the known bugs unaided** (bounds, IP/MAC, Copy UID, name limit) |
| 3 | Local Claude agent prototype: hypotheses → probes → triage, hardware-free first | ~1 week | ≥1 new confirmed finding; few false positives after the 3-runs rule |
| 4 | Stateful state-machine explorer overnight on the dedicated box | 1–2 weeks | Runs a night unattended; shrinks failures to short repros |
| 5 | Move to Managed Agents + self-hosted worker + schedule | days | Nightly runs with no laptop; spending cap holds |
| 6 | Coverage fingerprints + bandit weighting | later | More findings per night than phase 4 alone |

## Safety rules for any explorer or agent

- Act only through `libraries/` methods, with a deny-list enforced in code on the worker:
  never Reset All, never poll live `/stats` on a stopped test, never Release/Delete a
  port or testbed the run didn't create.
- Per-port Reset stays off-limits until its behavior is confirmed.
- No concurrent pytest sessions; stateful runs are serial.
- A person reviews every finding before it enters `netropy-ui-findings.md` or the suite.

## Before starting (blockers / questions for Travis)

- [ ] Which IP is the dedicated box, and which port pairs are cabled together?
- [ ] Automatic recovery when the Controller crashes or a link drops (service restart,
      reboot API, network power switch, VM snapshot revert)?
- [ ] Update CLAUDE.md: it still says the box is shared and forbids stateful runs
      without explicit permission. A nightly stateful explorer needs that rule
      rewritten for the dedicated box.
- [ ] OK to send product page text and traces to the Claude API? Who pays for
      API / Managed Agents usage?
- [ ] OK to describe this work (generically) on a resume?
