"""Moved to libraries/wan_api.py. This shim keeps `from wan_api import ...` in
tests working; new code imports from libraries.wan_api."""
from libraries.wan_api import (  # noqa: F401
    METRICS,
    STATS_RPC,
    WanApi,
)
