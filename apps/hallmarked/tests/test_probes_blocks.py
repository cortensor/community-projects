import json
import os
from pathlib import Path

import pytest

import hallmarked.probes as probes_pkg
from hallmarked.findings import FindingsLog
from hallmarked.probes import blocks
from hallmarked.probes.base import ProbeContext, load_probe, run_probes
from hallmarked.signing import generate_keypair
from hallmarked.verify import verify_bundle
from hallmarked.worker import prepare_home

from conftest import RUBRIC_DIR

# block -> (probe name, needs_live), exactly the blocks of plan 4 task 2
EXPECTED = {
    "execution": ("run_turn", False),
    "structured_output": ("output_type", False),
    "tools": ("tool_call", True),
    "permissions": ("approval_callback", True),
    "sessions": ("two_turns", False),
    "skills": ("named_selection", False),
    "memory": ("pinned_block", False),
    "tasks": ("cron_create_run", False),
    "mcp": ("publish_and_call", False),
    "delegation": ("handoff_subagent", False),
    "daemon": ("v1_turn", False),
    "diagnostics": ("doctor", False),
}

# echo outcomes from spikes/RESULTS.md (S1-S7), re-checked by the probe run
ECHO_STATUS = {
    "execution": "worked",
    "structured_output": "worked_with_workaround",
    "tools": "not_run",
    "permissions": "not_run",
    "sessions": "worked",
    "skills": "worked_with_workaround",
    "memory": "failed",
    "tasks": "worked_with_workaround",
    "mcp": "worked_with_workaround",
    "delegation": "worked_with_workaround",
    "daemon": "not_run",
    "diagnostics": "worked",
}


def _ctx(tmp_path, provider="echo") -> ProbeContext:
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    (tmp_path / "work").mkdir(exist_ok=True)
    return ProbeContext(home=home, provider=provider, model=provider, log=FindingsLog(tmp_path / "f.jsonl"),
                        timeout_s=60, scratch=tmp_path / "work")


# -- fast ------------------------------------------------------------------------------------

def test_registry_has_one_probe_per_block_with_honest_needs_live():
    loaded = [load_probe(p) for p in probes_pkg.PROBE_PATHS]
    assert sorted(p.block for p in loaded) == sorted(EXPECTED)
    for p in loaded:
        assert (p.name, p.needs_live) == EXPECTED[p.block], p.block
        assert "." not in p.block + p.name
    assert len(set(probes_pkg.PROBE_PATHS)) == len(probes_pkg.PROBE_PATHS)


def test_needs_live_probes_are_not_run_on_echo_with_the_exact_reason(tmp_path):
    live = [p for p in probes_pkg.PROBE_PATHS if load_probe(p).needs_live]
    assert len(live) == 2
    home = tmp_path / "home"
    home.mkdir()
    bundle = run_probes(live, {"echo": home}, tmp_path / "job", None, allow_echo=True, timeout_s=5)
    results = [json.loads(f.read_text()) for f in sorted((bundle / "probes").glob("*.json"))]
    assert {r["block"] for r in results} == {"tools", "permissions"}
    for r in results:
        assert r["status"] == "not_run" and r["reason"] == "needs a live provider" and r["offline"] is True
        assert r["duration_ms"] == 0 and r["findings"] == []


def test_pure_helpers():
    assert blocks.looks_like_characters(list("abc")) and not blocks.looks_like_characters([])
    assert not blocks.looks_like_characters(["ab"]) and not blocks.looks_like_characters("abc")
    assert blocks.brain_session_id("s", "s:abc") == "s::conv:s:abc"
    payload = {"traces": [{"decision_trace": {"memory_block_refs": []}},
                          {"decision_trace": {"memory_block_refs": ["blk-1"]}}, "junk"]}
    assert blocks.memory_block_refs(payload) == ["blk-1"]
    assert blocks.memory_block_refs({}) == []
    events = [{"event_type": "skill.prerouting", "data": {}},
              {"event_type": "skill.selected", "data": {"selected_skill_ids": ["a", "b"]}}]
    assert blocks.selected_skill_ids(events) == ["a", "b"] and blocks.selected_skill_ids(events[:1]) == []
    assert blocks.find_key({"a": [{"b": {"unix_seconds": 5}}]}, "unix_seconds") == 5
    assert blocks.find_key({"a": 1}, "x") is None
    assert blocks.CliResult(0, 'log\n{"ok": true}\n', "").json("t") == {"ok": True}
    with pytest.raises(blocks.ProbeStepError):
        blocks.CliResult(1, "no json", "boom").json("t")


def test_budget_refuses_a_step_when_time_is_up():
    with pytest.raises(blocks.ProbeStepError):
        blocks._Budget(2).step()
    assert 0 < blocks._Budget(60).step(cap=10) <= 10


def test_mcp_probe_takes_a_second_route_and_reports_the_weakest(tmp_path):
    class Two(blocks.McpProbe):
        def routes(self):
            return [lambda c, b: blocks.McpRoute("builtin", "worked", "a", {"x": 1}),
                    lambda c, b: blocks.McpRoute("custom", "failed", "b", {})]
    status, reason, details = Two().check(_ctx(tmp_path))
    assert status == "failed" and reason == "a | b"
    assert set(details) == {"builtin", "custom"} and details["builtin"]["x"] == 1


def test_mcp_probe_covers_builtin_and_hallmarked_tools():
    assert [r.__name__ for r in blocks.McpProbe().routes()] == ["route_builtin_tools", "route_hallmarked_tools"]


def test_daemon_probe_not_run_without_daemon_and_never_posts(tmp_path, monkeypatch):
    monkeypatch.setattr(blocks, "daemon_state", lambda ctx, block="daemon": ("unreachable", "127.0.0.1:18789"))
    r = blocks.DaemonProbe().run(_ctx(tmp_path))
    assert r.status == "not_run" and "never start a daemon" in r.reason and r.details["daemon"] == "unreachable"
    monkeypatch.setattr(blocks, "daemon_state", lambda ctx, block="daemon": ("mismatch", "127.0.0.1:18789"))
    assert "different config" in blocks.DaemonProbe().run(_ctx(tmp_path)).reason


def test_daemon_probe_posts_turn_only_when_a_daemon_answers(tmp_path, monkeypatch):
    from openminion.cli.transport import daemon_client
    seen = {}

    def fake_request(*, endpoint, method, path, payload=None, timeout_s=30.0, **kw):
        seen.update(method=method, path=path, payload=payload)
        return 200, {"ok": True, "turn": {"trace_id": "t1", "final_text": "openminion: hi"}}

    (tmp_path / "home" / ".openminion").mkdir(parents=True)
    (tmp_path / "home" / ".openminion" / "agents.json").write_text("{}")
    monkeypatch.setattr(blocks, "daemon_state", lambda ctx, block="daemon": ("ok", "127.0.0.1:1"))
    monkeypatch.setattr(daemon_client, "daemon_request", fake_request)
    monkeypatch.setattr(daemon_client, "resolve_daemon_endpoint", lambda path: daemon_client.DaemonEndpoint(path, "127.0.0.1", 1))
    r = blocks.DaemonProbe().run(_ctx(tmp_path))
    assert r.status == "worked" and (seen["method"], seen["path"]) == ("POST", "/v1/turn")
    assert r.details["trace_id"] == "t1"
    monkeypatch.setattr(daemon_client, "daemon_request", lambda **kw: (504, {"ok": False, "error": {"code": "turn_timeout"}}))
    r = blocks.DaemonProbe().run(_ctx(tmp_path))
    assert r.status == "failed" and "504" in r.reason and "turn_timeout" in r.reason


def test_probe_step_error_becomes_a_failed_result_with_one_line_reason(tmp_path):
    class Boom(blocks.BlockProbe):
        block, name = "x", "y"

        def check(self, ctx):
            raise blocks.ProbeStepError("step\nbroke")
    r = Boom().run(_ctx(tmp_path))
    assert r.status == "failed" and r.reason == "step broke" and r.offline is True


# -- slow: the core test ---------------------------------------------------------------------

def _stray_processes(marker: str) -> list[str]:
    found = []
    for p in Path("/proc").glob("[0-9]*"):
        try:
            env = (p / "environ").read_bytes().decode("utf-8", "replace")
            cmd = (p / "cmdline").read_bytes().decode("utf-8", "replace").replace("\0", " ")
        except OSError:
            continue
        if marker in env and str(os.getpid()) != p.name and "pytest" not in cmd:
            found.append(f"{p.name}: {cmd[:100]}")
    return found


@pytest.mark.slow
def test_all_probes_on_echo_give_the_plan0_outcomes_and_the_bundle_verifies(tmp_path):
    home = tmp_path / "job" / "homes" / "echo"
    prepare_home(home, "echo", "echo", RUBRIC_DIR)
    priv, pub = generate_keypair()
    bundle = run_probes(probes_pkg.PROBE_PATHS, {"echo": home}, tmp_path / "job", priv, allow_echo=True, timeout_s=240)

    report = verify_bundle(bundle, pub)
    assert report.ok, report.failures
    got = {}
    for f in sorted((bundle / "probes").glob("*.json")):
        r = json.loads(f.read_text())
        got[r["block"]] = r
    assert {b: r["status"] for b, r in got.items()} == ECHO_STATUS, {b: (r["status"], r["reason"]) for b, r in got.items()}
    for r in got.values():
        assert r["offline"] is True and r["provider"] == "echo" and r["openminion_version"]
        assert "\n" not in r["reason"]
        if r["status"] != "worked":
            assert r["reason"].strip()
        if r["status"] == "not_run":
            assert r["findings"] == [] or r["block"] == "daemon"
        else:
            assert r["findings"], f"{r['block']} recorded no findings-log lines"
            assert {f["block"] for f in r["findings"]} <= {r["block"]}
    # rough edges are cited, not hidden
    assert "S3/S7" in got["structured_output"]["reason"] and "#1004" in got["structured_output"]["reason"]
    assert "S5" in got["skills"]["reason"] and "S5" in got["memory"]["reason"] and "S5" in got["tasks"]["reason"]
    assert "S6" in got["mcp"]["reason"] and "entry-point registrar" in got["mcp"]["reason"]
    assert "not covered" not in got["mcp"]["reason"]
    hm = got["mcp"]["details"]["hallmarked_tools"]
    assert hm["status"] == "worked_with_workaround" and len(hm["tools_listed"]) == 2
    assert hm["verify_bundle_ok"] is False and hm["review_started"] is False
    assert "S7" in got["delegation"]["reason"] and "#774" in got["delegation"]["reason"]
    assert got["tools"]["reason"] == got["permissions"]["reason"] == "needs a live provider"
    assert "never start a daemon" in got["daemon"]["reason"]
    assert got["sessions"]["details"]["content_check"] == "not_run: needs a live provider"
    assert got["structured_output"]["details"]["list_case"] == "list of single characters, no exception"
    assert got["memory"]["details"]["memory_block_refs"] == 0 and got["memory"]["details"]["unpinned"] == 2
    assert got["tasks"]["details"]["run_state"] == "queued" and got["tasks"]["details"]["daemon"] == "unreachable"
    assert got["diagnostics"]["details"]["turn_smoke"] == "ok"
    # nothing left running for this job: no daemon, no mcp serve
    assert _stray_processes(str(tmp_path)) == []
