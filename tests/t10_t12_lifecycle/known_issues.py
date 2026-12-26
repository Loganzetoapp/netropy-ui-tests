"""xfail markers for confirmed product bugs (netropy-ui-findings.md), in one
place. Non-strict: a fixed bug shows up as XPASS, not as a failure, and the
marker (and the finding) should then be retired."""
import pytest

DOUBLE_CLICK_CLOSES_QUESTION = pytest.mark.xfail(
    strict=False,
    reason=(
        "Finding 'A double-click on Start does nothing on an inactive testbed' (5.0.35, "
        "2026-12-26): the second click closes the \"Testbed is Inactive\" question."
    ),
)

VXLAN_START_IDLE = pytest.mark.xfail(
    strict=False,
    reason=(
        "Finding 'VXLAN: activation succeeds but Start intermittently never begins traffic' "
        "(start returns traffic-running true with datapath IDLE; 2 of 3 runs, 2026-09-10; also "
        "seen in an ARP+DNS+VXLAN mix 2026-09-15)."
    ),
)

STOPPED_RUN_NOT_SHOWN = pytest.mark.xfail(
    strict=False,
    reason=(
        "Finding 'Statistics opened right after Stop never shows the saved run' (5.0.35, "
        "2026-12-26): the page asks for the runs twice in its first 2 s and never again."
    ),
)

STOPPED_RUN_NOT_LABELLED = pytest.mark.xfail(
    strict=False,
    reason=(
        "Finding 'A run stopped by hand is saved as completed' (5.0.35, 2026-12-26): "
        "end-reason \"completed\", and its row shows the configured duration."
    ),
)
