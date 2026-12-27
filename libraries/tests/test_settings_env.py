"""How `.env` and the environment combine in libraries/settings.py (spec
invariant 1). Picking a box on the dashboard relies on it: the runner sets
the box's values in the child's environment, and python-dotenv never
overrides a variable that is already set, even to an empty string, so
WAN_EMULATOR_URL="" means "no emulator" (a rewrite here caused the
2026-11-02 100%-loss incident).

Each case copies settings.py, paths.py and wan_license.py into a fresh
tmp/libraries/ with its own tmp/.env, and imports it in a subprocess with a
scrubbed environment: the repo's real .env never takes part."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

LIBRARIES = Path(__file__).resolve().parents[1]
COPIED = ("settings.py", "paths.py", "wan_license.py")
# What the import machinery needs; nothing the settings module reads.
KEEP = ("PATH", "HOME", "SYSTEMROOT", "TMPDIR", "LANG")


def _settings(tmp_path: Path, dotenv: str = None, env: dict = None, expr: str = "s.WAN_URL",
              cwd: Path = None):
    root = tmp_path / "repo"
    (root / "libraries").mkdir(parents=True)
    for name in COPIED:
        shutil.copy(LIBRARIES / name, root / "libraries" / name)
    (root / "libraries" / "__init__.py").write_text("")
    if dotenv is not None:
        (root / ".env").write_text(dotenv)
    child_env = {k: os.environ[k] for k in KEEP if k in os.environ}
    child_env["PYTHONPATH"] = str(root)
    child_env.update(env or {})
    proc = subprocess.run(
        [sys.executable, "-c", f"from libraries import settings as s; print(repr({expr}))"],
        cwd=cwd or root, env=child_env, capture_output=True, text=True, timeout=60,
    )
    assert proc.returncode == 0, proc.stderr[-800:]
    return proc.stdout.strip()


def test_dotenv_supplies_what_the_environment_does_not_set(tmp_path):
    assert _settings(tmp_path, dotenv="WAN_EMULATOR_URL=http://a\n") == "'http://a'"


def test_an_empty_value_in_the_environment_wins_over_dotenv(tmp_path):
    # The dashboard's "no emulator" box: the child must not fall back to .env.
    got = _settings(tmp_path, dotenv="WAN_EMULATOR_URL=http://a\n", env={"WAN_EMULATOR_URL": ""})
    assert got == "''"


def test_a_value_in_the_environment_wins_over_dotenv(tmp_path):
    got = _settings(tmp_path, dotenv="WAN_EMULATOR_URL=http://a\n", env={"WAN_EMULATOR_URL": "http://b"})
    assert got == "'http://b'"


def test_dotenv_is_found_from_the_repo_root_not_the_working_directory(tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / ".env").write_text("WAN_EMULATOR_URL=http://wrong\n")
    got = _settings(tmp_path, dotenv="WAN_EMULATOR_URL=http://a\n", cwd=elsewhere)
    assert got == "'http://a'"


def test_defaults_with_no_dotenv(tmp_path):
    expr = "(s.WAN_ENGINE, s.WAN_NTG_PORTS, s.TRAFFIC_PORTS, s.SS_PORTS, s.DRAFT_PORTS, s.WAN_LICENSE_EXPIRES)"
    assert _settings(tmp_path, expr=expr) == "(2, (3, 4), (3, 4), (3, 4), (1, 2), None)"


def test_a_second_port_pair_only_where_the_box_has_one(tmp_path):
    expr = "s.SECOND_TRAFFIC_PORTS"
    assert _settings(tmp_path / "a", expr=expr) == "()"
    assert _settings(tmp_path / "b", dotenv="NTG_SECOND_TRAFFIC_PORTS=3,4\n", expr=expr) == "(3, 4)"


def test_an_unreadable_license_date_is_none_and_the_import_still_succeeds(tmp_path):
    assert _settings(tmp_path, dotenv="WAN_LICENSE_EXPIRES=soon\n", expr="s.WAN_LICENSE_EXPIRES") == "None"


def test_the_dashboards_env_box_has_the_same_defaults_as_settings(monkeypatch):
    from webapp import targets

    monkeypatch.setenv("WAN_EMULATOR_URL", "http://192.0.2.10")
    monkeypatch.delenv("WAN_ENGINE", raising=False)
    monkeypatch.delenv("WAN_NTG_PORTS", raising=False)
    box = targets.env_box()
    assert (box["wan_engine"], box["wan_ports"]) == (2, "3,4")


@pytest.mark.parametrize("name", COPIED)
def test_the_copied_modules_import_only_each_other(name):
    """If settings.py grows an import of another libraries/ module, the
    copies above stop being a faithful stand-in: fail here first."""
    allowed = {"libraries", "libraries.paths", "libraries.wan_license"}
    for line in (LIBRARIES / name).read_text().splitlines():
        if line.startswith(("from libraries", "import libraries")):
            module = line.split()[1]
            assert module in allowed, f"{name}: {line}"
