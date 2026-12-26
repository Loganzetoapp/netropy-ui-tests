"""Shared page objects for the Netropy suites. Selectors live here and
only here: a UI change gets fixed once. See libraries/README.md.

The names below are imported on first use, so `import libraries.paths`
(scripts/, webapp/) loads neither Playwright nor .env."""
import importlib
from typing import Any, List

# Exported name -> the module that defines it.
_EXPORTS = {
    "BasePage": "libraries.base_page",
    "CreateSessionStrikeTestbedPage": "libraries.create_SS_testbed_page",
    "CreateTestbedPage": "libraries.create_TE_testbed_page",
    "DashboardPage": "libraries.dashboard_page",
    "LoginPage": "libraries.login_page",
    "PortSpec": "libraries.testbed_spec",
    "PortsBusyError": "libraries.errors",
    "RunPage": "libraries.run_page",
    "RunResult": "libraries.traffic_engine",
    "SessionStrikeEditorPage": "libraries.session_strike_editor_page",
    "StreamSpec": "libraries.testbed_spec",
    "SystemBadStateError": "libraries.errors",
    "TestbedEditorPage": "libraries.testbed_editor_page",
    "TestbedSpec": "libraries.testbed_spec",
    "TrafficEngine": "libraries.traffic_engine",
    "UnitHealth": "libraries.unit_health",
}
__all__ = sorted(_EXPORTS)


def __getattr__(name: str) -> Any:
    try:
        module = _EXPORTS[name]
    except KeyError:
        # Also how `from libraries import settings` finds the submodule.
        raise AttributeError(f"module 'libraries' has no attribute {name!r}") from None
    value = getattr(importlib.import_module(module), name)
    globals()[name] = value
    return value


def __dir__() -> List[str]:
    return sorted(set(globals()) | set(_EXPORTS))
