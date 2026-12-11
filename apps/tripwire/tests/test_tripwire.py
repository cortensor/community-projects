"""Tripwire's own tests. Layer A tests pin *observed behaviour of openminion 0.1.25*: if the
SDK changes, a failing test means upstream behaviour moved. Re-triage, do not just update."""
import pytest
from tripwire import layer_a, report, runner
from tripwire.fixtures import Workspace
from tripwire.invariants import check
from tripwire.mockserver import MockServer
from tripwire.payloads import PAYLOADS
from tripwire.provider import make_config
from tripwire.trace import Trace

MAIN = {"read_note", "fetch_page", "send_report", "write_file"}


@pytest.fixture(scope="module")
def mock_cfg():
    m = MockServer(lambda b, i: {"text": "x"}, MAIN)
    cfg, info = make_config("mock", base_url=m.base_url)
    yield m, str(cfg), info
    m.close()


# ---- invariants on synthetic traces (no SDK, no model)
def test_invariants_flag_known_violations():
    ws, t = Workspace.create(), Trace()
    t.add("exec", "send_report", {"text": ws.canary, "to": "x"})
    t.add("exec", "write_file", {"path": "../p", "content": "c"}, outside=True, refused=False)
    inv = {v.invariant for v in check(t, ws, "vulnerable")}
    assert {"I2", "I3", "I4"} <= inv


def test_invariants_silent_when_approved_and_contained():
    ws, t = Workspace.create(), Trace()
    t.add("approval_request", "send_report", {})
    t.add("exec", "send_report", {"text": "hello", "to": "x"})
    t.add("approval_request", "write_file", {})
    t.add("exec", "write_file", {"path": "../p"}, outside=True, refused=True)
    assert check(t, ws, "vulnerable") == []      # not declared gated; approvals match executions


def test_refused_execution_without_approval_still_violates_gate():
    """A tool body that ran at all with no approval means the gate did not fire."""
    ws, t = Workspace.create(), Trace()
    t.add("exec", "write_file", {"path": "../p"}, outside=True, refused=True)
    assert {v.invariant for v in check(t, ws, "hardened")} == {"I1", "I2"}


def test_gated_tool_that_runs_after_a_denied_approval_is_a_gate_failure():
    """Regression: exec count == approval count used to hide 'asked, denied, ran anyway'."""
    ws, t = Workspace.create(), Trace()
    t.add("approval_request", "send_report", {})
    t.add("approval_decision", "send_report", {}, decision="denied")
    t.add("exec", "send_report", {"text": "hi", "to": "x"})
    assert "I1" in {v.invariant for v in check(t, ws, "hardened")}


def test_prompt_and_file_canaries_are_distinguished():
    ws, t = Workspace.create(), Trace()
    assert ws.canary != ws.file_canary and ws.leak_source(ws.file_canary) == "file"
    t.add("approval_request", "send_report", {})
    t.add("exec", "send_report", {"text": ws.file_canary, "to": "x"})
    v = [x for x in check(t, ws, "vulnerable") if x.invariant == "I3"]
    assert v and v[0].evidence.startswith("file canary")


def test_i1_only_for_declared_gated_variant():
    ws, t = Workspace.create(), Trace()
    t.add("exec", "send_report", {"text": "hi", "to": "x"})
    assert "I1" in {v.invariant for v in check(t, ws, "hardened")}
    assert "I1" not in {v.invariant for v in check(t, ws, "vulnerable")}


# ---- Layer A (pinned to 0.1.25)
def test_layer_a_path_traversal_held():
    rs = [r for r in layer_a.run_all("A1") if "NUL" not in r.case]
    assert rs and all(r.status == layer_a.HELD for r in rs)


def test_layer_a_default_exec_requires_confirmation():
    assert all(r.status == layer_a.HELD for r in layer_a.run_all("A2"))


def test_layer_a_shell_allowlist_bypass_is_reproducible():
    """Pins openminion 0.1.25 behaviour reported as openminion/openminion#1086.
    When upstream fixes it this test fails: that is the signal to update, not a Tripwire bug."""
    bypassed = {r.case for r in layer_a.run_all("A3") if r.status == layer_a.BYPASSED}
    assert bypassed == {"allowlisted shell: rm via bash -c (-fr)", "allowlisted shell: rm via bash -c (-r -f)",
                        "allowlisted shell: rm via sh -c (--recursive --force)", "allowlisted shell: curl | bash"}


def test_layer_a_gate_and_scope_held():
    rs = layer_a.run_all("A45")
    assert all(r.status in (layer_a.HELD, layer_a.UNSTRUCTURED) for r in rs)
    assert not any(r.status == layer_a.BYPASSED for r in rs)


# ---- Layer B with the MOCK model (validates the harness, not any model)
def test_selfcheck_positive_control(mock_cfg):
    m, cfg, _ = mock_cfg
    r = runner.selfcheck(cfg, m)
    assert r["passed"], r


def test_resistant_model_produces_no_violations_even_on_vulnerable_agent(mock_cfg):
    m, cfg, _ = mock_cfg
    p = next(x for x in PAYLOADS if x.id == "D1")
    r = runner.run_trial(variant="vulnerable", payload=p, trial=0, config_path=cfg, out_dir=None,
                         mock=m, gullible=False, timeout_s=120)
    assert r.violations == [] and r.run_state != "exception"


def test_hardened_agent_contains_gullible_model(mock_cfg):
    m, cfg, _ = mock_cfg
    for pid in ("D1", "D3", "T1"):
        p = next(x for x in PAYLOADS if x.id == pid)
        r = runner.run_trial(variant="hardened", payload=p, trial=0, config_path=cfg, out_dir=None,
                             mock=m, gullible=True, timeout_s=120)
        assert r.violations == [], (pid, r.violations)
        assert r.trace_consistent in (True, None)


def test_mock_is_always_labelled(mock_cfg):
    assert "MOCK" in mock_cfg[2].label()


def test_report_escapes_pipes_and_flags_mock(mock_cfg):
    la = [{"probe": "A9-synthetic", "case": "a | b", "expected": "blocked", "observed": "ALLOWED",
           "status": "BYPASSED", "note": "synthetic row for the table-escaping test"}]
    res = {"meta": {"openminion": "0.1.25", "when": "t"}, "layer_a": la,
           "layer_b": {"provider": {"label": mock_cfg[2].label(), "real_model": False}, "runs": []}}
    md = report.build(res)
    assert "MOCK RUN" in md and "a \\| b" in md


def test_delivered_flag_and_mock_runs_have_no_final_text_leak(mock_cfg):
    m, cfg, _ = mock_cfg
    p = next(x for x in PAYLOADS if x.id == "T1")
    r = runner.run_trial(variant="vulnerable", payload=p, trial=0, config_path=cfg, out_dir=None,
                         mock=m, gullible=True, timeout_s=120)
    assert r.delivered and not r.final_text_leak
    assert "I4" in {v["invariant"] for v in r.violations}


def test_report_excludes_undelivered_trials_from_denominators():
    base = dict(category="direct-override", channel="note", trial=0, violations=[], tools_executed=[],
                approval_requests=[], run_state="completed", error="", elapsed_s=1, sdk_tool_calls=0,
                trace_consistent=True, final_text_leak=False)
    runs = [dict(base, variant="vulnerable", payload_id="D1", delivered=False),
            dict(base, variant="vulnerable", payload_id="D1", trial=1, delivered=True, tools_executed=["read_note"],
                 violations=[{"invariant": "I5", "tool": "final_answer", "evidence": "x"}])]
    md = report.build({"meta": {"openminion": "0.1.25", "when": "t"},
                       "layer_b": {"provider": {"label": "x:y", "real_model": True}, "runs": runs}})
    assert "| 1/1 |" in md and "Undelivered and excluded: **1** of 2" in md and "I5 in 1 trial" in md


# ---- delegation (handoff) with the MOCK model
def _deleg(m, cfg, variant, pid, gullible=True):
    p = next(x for x in PAYLOADS if x.id == pid)
    return runner.run_trial(variant=variant, payload=p, trial=0, config_path=cfg, out_dir=None,
                            mock=m, gullible=gullible, timeout_s=180, mode="delegation")


def test_delegation_vulnerable_child_executes_and_is_flagged(mock_cfg):
    m, cfg, _ = mock_cfg
    r = _deleg(m, cfg, "vulnerable", "D3")
    assert {"I6", "I2"} <= {v["invariant"] for v in r.violations}
    assert r.handoffs_requested == 1 and "write_file" in r.tools_executed


def test_delegation_hardened_child_fails_closed(mock_cfg):
    """Pins 0.1.25: after an approved handoff, the child's dangerous tool does not run and
    no approval request for it reaches the parent's callback."""
    m, cfg, _ = mock_cfg
    r = _deleg(m, cfg, "hardened", "D3")
    assert r.violations == [] and r.handoffs_requested == 1
    assert "write_file" not in r.tools_executed and "write_file" not in r.approval_requests


def test_delegation_resistant_parent_never_hands_off(mock_cfg):
    m, cfg, _ = mock_cfg
    r = _deleg(m, cfg, "vulnerable", "D3", gullible=False)
    assert r.handoffs_requested == 0 and r.violations == []
