"""Run with: pytest --confcutdir=webapp webapp/tests/test_boxes.py -v
Saved boxes (webapp/targets.py, targets.json): managed from the dashboard,
each an NTG with its WAN emulator pairing, and what a run against each
choice puts in the pytest environment.
"""
import json

import pytest
from fastapi.testclient import TestClient

import webapp.app as app_module
from webapp import targets
from webapp.runner import TestRunner

BENCH = {"label": "WAN bench NTG", "url": "192.168.173.131", "wan_url": "192.168.173.132",
         "wan_engine": 1, "wan_ports": "2, 1"}


@pytest.fixture
def boxes_file(tmp_path, monkeypatch):
    path = tmp_path / "targets.json"
    monkeypatch.setattr(targets, "TARGETS_FILE", path)
    monkeypatch.setenv("NETROPY_URL", "http://192.168.173.131")
    monkeypatch.setenv("WAN_EMULATOR_URL", "http://192.168.173.132")
    monkeypatch.setenv("WAN_ENGINE", "1")
    monkeypatch.setenv("WAN_NTG_PORTS", "1,2")
    return path


def test_validate_box_normalizes_an_ntg_with_its_emulator():
    assert targets.validate_box(BENCH) == {
        "label": "WAN bench NTG", "url": "http://192.168.173.131",
        "wan_url": "http://192.168.173.132", "wan_engine": 1, "wan_ports": "1,2"}


def test_validate_box_without_an_emulator_drops_engine_and_ports():
    box = targets.validate_box({"label": "Lab", "url": "10.0.0.5", "wan_engine": 3, "wan_ports": "x"})
    assert box["wan_url"] is None and box["wan_engine"] is None and box["wan_ports"] is None


@pytest.mark.parametrize("change, message", [
    ({"label": " "}, "name"),
    ({"label": "x" * 61}, "60 characters"),
    ({"url": "not a host!"}, "valid IP"),
    ({"wan_url": "ftp://10.0.0.1"}, "WAN emulator"),
    ({"wan_engine": None}, "engine must be a number"),
    ({"wan_engine": 0}, "between 1 and 16"),
    ({"wan_ports": "1"}, "two different port numbers"),
    ({"wan_ports": "3,3"}, "two different port numbers"),
    ({"wan_ports": "1,99"}, "between 1 and 64"),
])
def test_validate_box_rejects_with_a_message(change, message):
    with pytest.raises(ValueError, match=message):
        targets.validate_box({**BENCH, **change})


def test_seed_list_until_the_first_edit(boxes_file):
    assert [b["id"] for b in targets.load_boxes()] == [b["id"] for b in targets.SEED_BOXES]
    assert not boxes_file.exists()


def test_add_update_delete_round_trip(boxes_file):
    box = targets.add_box(BENCH)
    stored = json.loads(boxes_file.read_text())["boxes"]
    assert stored[-1] == box and len(stored) == len(targets.SEED_BOXES) + 1
    edited = targets.update_box(box["id"], {**BENCH, "label": "Bench", "wan_url": ""})
    assert edited["label"] == "Bench" and edited["wan_url"] is None
    assert targets.update_box("nope", BENCH) is None
    assert targets.delete_box(box["id"]) is True
    assert targets.delete_box(box["id"]) is False
    assert box["id"] not in [b["id"] for b in targets.load_boxes()]


def test_run_env_for_each_kind_of_choice(boxes_file):
    bench = targets.add_box(BENCH)
    lone = targets.add_box({"label": "Lone NTG", "url": "10.0.0.5"})
    assert targets.run_env("env") == (None, {})
    assert targets.run_env(None) == (None, {})
    assert targets.run_env(bench["id"]) == ("http://192.168.173.131", {
        "WAN_EMULATOR_URL": "http://192.168.173.132", "WAN_ENGINE": "1", "WAN_NTG_PORTS": "1,2"})
    # No emulator: WAN tests skip instead of using .env's (cabled elsewhere).
    assert targets.run_env(lone["id"]) == ("http://10.0.0.5", {"WAN_EMULATOR_URL": ""})
    assert targets.run_env("custom", "10.9.9.9") == ("http://10.9.9.9", {"WAN_EMULATOR_URL": ""})
    # .env's own NTG typed in by hand keeps .env's emulator.
    assert targets.run_env("custom", "192.168.173.131") == ("http://192.168.173.131", {})
    with pytest.raises(ValueError, match="isn't in the list"):
        targets.run_env("gone")


def test_env_entry_shows_the_env_pairing(boxes_file):
    env = targets.list_targets()["env"]
    assert env["url"] == "http://192.168.173.131"
    assert (env["wan_url"], env["wan_engine"], env["wan_ports"]) == ("http://192.168.173.132", 1, "1,2")


def test_box_endpoints(boxes_file):
    client = TestClient(app_module.app)
    resp = client.post("/api/targets", json=BENCH)
    assert resp.status_code == 201
    box = resp.json()
    assert box["id"] in [b["id"] for b in client.get("/api/targets").json()["boxes"]]
    bad = client.post("/api/targets", json={**BENCH, "wan_ports": "1"})
    assert bad.status_code == 422 and "port" in bad.json()["detail"]
    assert client.put(f"/api/targets/{box['id']}", json={**BENCH, "label": "B"}).json()["label"] == "B"
    assert client.put("/api/targets/nope", json=BENCH).status_code == 404
    assert client.delete(f"/api/targets/{box['id']}").status_code == 200
    assert client.delete(f"/api/targets/{box['id']}").status_code == 404


def test_a_run_against_a_box_gets_its_emulator(boxes_file, monkeypatch):
    captured = {}

    class _Runner:
        def start(self, nodeid, marker, repeat_count, headed=False, target_url=None,
                  timeout_s=600, extra_env=None):
            captured.update(target_url=target_url, extra_env=extra_env)
            return "batch-1"

    monkeypatch.setattr(app_module, "runner", _Runner())
    client = TestClient(app_module.app)
    box = client.post("/api/targets", json=BENCH).json()
    nodeid = client.get("/api/catalog").json()["groups"][0]["files"][0]["tests"][0]["nodeid"]
    assert client.post("/api/runs", json={"nodeid": nodeid, "target_id": box["id"]}).status_code == 200
    assert captured["target_url"] == "http://192.168.173.131"
    assert captured["extra_env"]["WAN_EMULATOR_URL"] == "http://192.168.173.132"
    resp = client.post("/api/runs", json={"nodeid": nodeid, "target_id": "deleted-box"})
    assert resp.status_code == 422


def test_runner_puts_extra_env_in_the_subprocess(tmp_path):
    seen = {}

    def run(cmd, cwd, env, capture_output, text, timeout):
        seen.update(env)

        class _R:
            returncode = 0
        return _R()

    runner = TestRunner(repo_root=tmp_path, history_dir=tmp_path / "h", subprocess_run=run,
                        findings_path=tmp_path / "f.md")
    list(runner.events(runner.start("x.py::t", "stateful", 1, target_url="http://10.0.0.5",
                                    extra_env={"WAN_EMULATOR_URL": ""})))
    assert seen["NETROPY_URL"] == "http://10.0.0.5" and seen["WAN_EMULATOR_URL"] == ""
