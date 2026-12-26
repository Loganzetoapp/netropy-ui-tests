"""Where the library gets its targets and credentials: `.env` at the repo
root, never hardcoded (CLAUDE.md). Imported by every page object."""
import os

from dotenv import load_dotenv

from libraries import paths
from libraries.wan_license import parse_date

ROOT = paths.ROOT
load_dotenv(ROOT / ".env")

NTG_URL = os.environ.get("NETROPY_URL", "").rstrip("/")
NTG_USER = os.environ.get("NETROPY_USER", "")
NTG_PASS = os.environ.get("NETROPY_PASS", "")

WAN_URL = os.environ.get("WAN_EMULATOR_URL", "").rstrip("/")
WAN_USER = os.environ.get("WAN_EMULATOR_USER", "")
WAN_PASS = os.environ.get("WAN_EMULATOR_PASS", "")
# The day the emulator's temporary license ends (YYYY-MM-DD). From then on,
# WAN tests skip while its License Installation notice is still up
# (libraries/wan_license.py). Unset or invalid: never skip for it.
WAN_LICENSE_EXPIRES = parse_date(os.environ.get("WAN_LICENSE_EXPIRES"))
# Let WAN tests borrow an Engine 2 that someone else left configured but
# idle (no traffic), and put it back after the session (libraries/wan_preflight.py).
WAN_BORROW_IDLE_ENGINE = os.environ.get("WAN_BORROW_IDLE_ENGINE", "").lower() in ("1", "true", "yes")
# The bench's cabling: NTG port A -> emulator engine WAN_ENGINE -> NTG port B,
# with the lower NTG port on the engine's first port (the path's source side).
# Defaults are the original .212/.213 bench (Engine 2, Ports 3/4); the
# .131/.132 bench (2026-10-30) is WAN_ENGINE=1, WAN_NTG_PORTS=1,2.
WAN_ENGINE = int(os.environ.get("WAN_ENGINE") or 2)
WAN_NTG_PORTS = tuple(sorted(int(p) for p in (os.environ.get("WAN_NTG_PORTS") or "3,4").split(",")))
# The two ports hardware-free tests build their drafts on (a draft reserves
# nothing, so any two ports the unit has will do).
DRAFT_PORTS = tuple(sorted(int(p) for p in (os.environ.get("NTG_DRAFT_PORTS") or "1,2").split(",")))

# The appliance saves a testbed name longer than this, then permanently
# 502s on activate for it (project bugs, 2026-09-09).
MAX_TESTBED_NAME_LEN = 15
# The NTG port pair the Traffic Engine traffic tests (T10-T12, T14) run on.
# Default: the original .212 bench's Ports 3/4; .135 has only Ports 1/2.
TRAFFIC_PORTS = tuple(int(p) for p in (os.environ.get("NTG_TRAFFIC_PORTS") or "3,4").split(","))
# A second cabled pair, for a test that runs two testbeds at once. Empty (the
# default) on a unit without one, such as .135: that test skips.
SECOND_TRAFFIC_PORTS = tuple(
    int(p) for p in (os.environ.get("NTG_SECOND_TRAFFIC_PORTS") or "").split(",") if p.strip()
)
# Session Strike tests (tests/t23_session_strike): the Server port and the
# Client port of the two-port cases; the first is the lone Client of the
# single-port cases, which connects to SS_TARGET_IP (an external server).
SS_PORTS = tuple(int(p) for p in (os.environ.get("NTG_SS_PORTS") or "3,4").split(","))
SS_TARGET_IP = os.environ.get("SS_TARGET_IP") or "10.10.10.100"
# The Create Testbed name field (since 5.0.14): maxlength 16, longer input is cut.
MAX_TESTBED_NAME_FIELD_LEN = 16
