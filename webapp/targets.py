"""Which Netropy box a dashboard-triggered run points at.

The suite itself reads NETROPY_URL and, for WAN tests, WAN_EMULATOR_URL /
WAN_ENGINE / WAN_NTG_PORTS (libraries/settings.py). The person clicking Run
picks a box: "From .env" (nothing overridden), one of the saved boxes, or a
custom address. The choice reaches the pytest subprocess as those
variables, so the suite needs no changes to support more than one box.

Saved boxes live in targets.json next to this file and are added, edited
and deleted from the dashboard (the Run dialog's "Manage boxes"). Each box
is an NTG and, optionally, the WAN emulator it's cabled through: the
emulator, the engine, and the two NTG ports on that engine. The NTG and
its emulator always travel together: a box without an emulator, or a
custom address, runs WAN tests with no emulator, so they skip instead of
sending traffic through an emulator cabled to some other NTG (2026-11-02:
.212 traffic, .131's emulator, 100% loss).
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
import threading
import uuid
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

TARGETS_FILE = Path(__file__).resolve().parent / "targets.json"
# targets.json's first contents, when it doesn't exist yet: the list that
# used to be hardcoded here. The emulator pairing isn't known for these;
# add it from the dashboard.
SEED_BOXES = [
    {"id": "ntg-212", "label": "NTG lab unit", "url": "http://192.168.173.212"},
    {"id": "ntg-111", "label": "Legacy NTG 4.0 VM", "url": "http://192.168.173.111:8080"},
]
ENV_ID = "env"
CUSTOM_ID = "custom"
MAX_LABEL_LEN = 60

_lock = threading.Lock()

_HOSTNAME_RE = re.compile(r"^(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$")


def normalize_target_url(raw: str) -> str:
    """Return a canonical `scheme://host[:port]` for a user-typed target,
    or raise ValueError with a message fit to show the user.

    Accepts a bare IP/hostname (http:// is assumed). Rejects paths, query
    strings and embedded credentials — this value ends up in a subprocess
    environment and in run history, so it should only ever be a box
    address."""
    value = (raw or "").strip()
    if not value:
        raise ValueError("Enter an IP address or URL for the target box.")
    if "://" not in value:
        value = "http://" + value
    parts = urlsplit(value)
    if parts.scheme not in ("http", "https"):
        raise ValueError("Target must use http:// or https://.")
    if parts.username or parts.password:
        raise ValueError("Don't put credentials in the target URL — they come from .env.")
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        raise ValueError("Target should be just the box address, e.g. http://192.168.173.89")
    host = parts.hostname or ""
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if not _HOSTNAME_RE.match(host):
            raise ValueError(f"{host or raw!r} isn't a valid IP address or hostname.")
    try:
        port = parts.port
    except ValueError:
        raise ValueError("Port must be a number between 1 and 65535.")
    netloc = f"[{host}]" if ":" in host else host
    if port is not None:
        netloc += f":{port}"
    return f"{parts.scheme}://{netloc}"


def default_target() -> str:
    """The .env NETROPY_URL if set and valid, else the first saved box."""
    env_url = os.environ.get("NETROPY_URL", "")
    try:
        return normalize_target_url(env_url)
    except ValueError:
        boxes = load_boxes()
        return boxes[0]["url"] if boxes else ""


def env_box() -> dict:
    """What "From .env" runs against: .env's NTG and emulator settings."""
    wan_url = os.environ.get("WAN_EMULATOR_URL", "").strip()
    try:
        wan_url = normalize_target_url(wan_url) if wan_url else None
    except ValueError:
        wan_url = None
    return {
        "id": ENV_ID, "label": "From .env", "url": default_target(), "wan_url": wan_url,
        "wan_engine": int(os.environ.get("WAN_ENGINE") or 2) if wan_url else None,
        "wan_ports": (os.environ.get("WAN_NTG_PORTS") or "3,4") if wan_url else None,
    }


# --- saved boxes (targets.json) -------------------------------------------

def load_boxes(path: Path = None) -> list[dict]:
    path = path or TARGETS_FILE
    if not path.exists():
        return [dict(b, wan_url=None, wan_engine=None, wan_ports=None) for b in SEED_BOXES]
    return json.loads(path.read_text())["boxes"]


def _save_boxes(boxes: list[dict], path: Path) -> None:
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"boxes": boxes}, indent=2) + "\n")
    tmp.replace(path)  # atomic: a reader never sees half a file


def validate_box(data: dict) -> dict:
    """A box as typed in the dashboard -> its stored form, or ValueError
    with a message fit to show next to the form."""
    label = str(data.get("label") or "").strip()
    if not label:
        raise ValueError("Give the box a name.")
    if len(label) > MAX_LABEL_LEN:
        raise ValueError(f"Keep the name to {MAX_LABEL_LEN} characters.")
    box = {"label": label, "url": normalize_target_url(str(data.get("url") or "")),
           "wan_url": None, "wan_engine": None, "wan_ports": None}
    wan_url = str(data.get("wan_url") or "").strip()
    if not wan_url:
        return box  # an NTG on its own: WAN tests skip on it
    try:
        box["wan_url"] = normalize_target_url(wan_url)
    except ValueError as exc:
        raise ValueError(f"WAN emulator: {exc}")
    try:
        engine = int(data.get("wan_engine"))
    except (TypeError, ValueError):
        raise ValueError("WAN engine must be a number, e.g. 1.")
    if not 1 <= engine <= 16:
        raise ValueError("WAN engine must be between 1 and 16.")
    ports = [p.strip() for p in str(data.get("wan_ports") or "").split(",") if p.strip()]
    if len(ports) != 2 or not all(p.isdigit() for p in ports) or ports[0] == ports[1]:
        raise ValueError("NTG ports on the emulator: two different port numbers, e.g. 1,2.")
    a, b = sorted(int(p) for p in ports)
    if not 1 <= a <= 64 or not 1 <= b <= 64:
        raise ValueError("NTG port numbers must be between 1 and 64.")
    box["wan_engine"], box["wan_ports"] = engine, f"{a},{b}"
    return box


def add_box(data: dict, path: Path = None) -> dict:
    path = path or TARGETS_FILE
    box = validate_box(data)
    with _lock:
        boxes = load_boxes(path)
        box = {"id": uuid.uuid4().hex[:8], **box}
        _save_boxes(boxes + [box], path)
    return box


def update_box(box_id: str, data: dict, path: Path = None) -> Optional[dict]:
    """The updated box, or None when there's no box `box_id`."""
    path = path or TARGETS_FILE
    box = validate_box(data)
    with _lock:
        boxes = load_boxes(path)
        for i, old in enumerate(boxes):
            if old["id"] == box_id:
                boxes[i] = {"id": box_id, **box}
                _save_boxes(boxes, path)
                return boxes[i]
    return None


def delete_box(box_id: str, path: Path = None) -> bool:
    path = path or TARGETS_FILE
    with _lock:
        boxes = load_boxes(path)
        kept = [b for b in boxes if b["id"] != box_id]
        if len(kept) == len(boxes):
            return False
        _save_boxes(kept, path)
    return True


def list_targets() -> dict:
    """For the Run dialog: "From .env", then the saved boxes. `presets` is
    every choice in order (each has a url), kept for older callers."""
    env, boxes = env_box(), load_boxes()
    return {"default": env["url"], "env": env, "boxes": boxes, "presets": [env] + boxes}


def run_env(target_id: Optional[str], custom_url: Optional[str] = None) -> tuple:
    """(NETROPY_URL override or None, other env overrides) for a run
    against `target_id`: ENV_ID / None = .env as it is; a saved box = its
    NTG and emulator; CUSTOM_ID = `custom_url`, whose WAN tests skip unless
    it's .env's own NTG. ValueError for an unknown box or a bad address."""
    if target_id in (None, "", ENV_ID) and not custom_url:
        return None, {}
    if target_id in (None, "", CUSTOM_ID):
        url = normalize_target_url(custom_url or "")
        if url == default_target():
            return url, {}
        return url, {"WAN_EMULATOR_URL": ""}
    box = next((b for b in load_boxes() if b["id"] == target_id), None)
    if box is None:
        raise ValueError("That box isn't in the list any more; pick another.")
    extra = {"WAN_EMULATOR_URL": box.get("wan_url") or ""}
    if box.get("wan_url"):
        extra["WAN_ENGINE"] = str(box["wan_engine"])
        extra["WAN_NTG_PORTS"] = box["wan_ports"]
    return box["url"], extra
