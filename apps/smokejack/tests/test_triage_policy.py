"""A step held at an action-policy confirmation is not a "tools hidden" (#248) regression."""

import pytest

from smokejack.checks import CheckFile, CheckFileError, KnownIssue, parse_checks
from smokejack.compare import _note
from smokejack.redact import Redactor
from smokejack.report import build_report, exposed_tools, policy_block, render_markdown, triage_for, triage_label
from test_diagnose import fake_result

PROMPT = ("openminion: Policy confirmation required.\nlookup_order\nRisk: write\nSide effects: local\n"
          "Reversibility: unknown\nReason: UNKNOWN_REVERSIBILITY\nChoices: allow_once, allow_session, deny\n"
          "Reply exactly yes or allow_once to allow once, session or allow_session to allow this tool for the "
          "session, or no or deny to cancel.\nsession=sdk-tool-example")

ENTRY_EXPOSED = {"t": 8.8, "event": "llm.call.completed", "purpose": "entry", "tool_schema_count": 1,
                 "exposed_tool_count": 1, "entry_tool_spec_count": 1, "finish_reason": "stop"}
POLICY = {"t": 8.9, "event": "policy.applied", "outcome": "REQUIRE_CONFIRMATION"}


def checks_248(symptom="tool_hidden"):
    return CheckFile(name="OpenMinion", repo="o/r", steps=[], known={
        "#248": KnownIssue("#248", "tools hidden", "https://example.test/248", "closed", "0.1.5", symptom)})


def blocked_result(stdout=PROMPT, events=(ENTRY_EXPOSED, POLICY)):
    """The 0.1.14 tool_agent run: tool exposed, the forced call held for confirmation, #248 marked fixed."""
    r = fake_result()
    r.stdout = stdout
    r.key_events = [dict(e) for e in events]
    r.regressions = ["#248"]
    r.unexplained = 1
    return r


def test_policy_prompt_with_exposed_tool_is_a_policy_confirmation_not_a_regression():
    t = triage_for(blocked_result(), checks_248())
    assert t["kind"] == "policy-confirmation" and t["refs"] == []
    assert t["policy"] == {"tool": "lookup_order", "risk": "write", "reason": "UNKNOWN_REVERSIBILITY",
                           "source": "stdout and telemetry"}
    assert "exposed_tool_count=1" in t["note"] and "not #248" in t["note"]
    assert triage_label(t) == "policy confirmation: lookup_order (Risk: write)"


def test_telemetry_alone_is_enough_to_spot_the_block():
    r = blocked_result(stdout="session=sdk-tool-example")
    assert policy_block(r)["source"] == "telemetry"
    t = triage_for(r, checks_248())
    assert t["kind"] == "policy-confirmation" and triage_label(t) == "policy confirmation"


def test_stdout_prompt_alone_is_enough_when_telemetry_has_no_policy_event():
    r = blocked_result(events=(ENTRY_EXPOSED,))
    assert policy_block(r)["source"] == "stdout"
    assert triage_for(r, checks_248())["kind"] == "policy-confirmation"


def test_hidden_tool_is_still_a_248_regression():
    r = blocked_result(stdout="order A-104", events=({"t": 1, "event": "llm.call.completed", "purpose": "entry",
                                                      "tool_schema_count": 0, "exposed_tool_count": 0},))
    assert exposed_tools(r) == 0 and policy_block(r) is None
    t = triage_for(r, checks_248())
    assert t["kind"] == "regression" and t["refs"][0]["ref"] == "#248"


def test_hidden_tool_with_a_policy_event_is_still_the_regression():
    # exposed_tool_count == 0 means the model never saw the tool, whatever else happened
    r = blocked_result(stdout="", events=({"t": 1, "event": "llm.call.completed", "purpose": "entry",
                                           "exposed_tool_count": 0}, POLICY))
    assert triage_for(r, checks_248())["kind"] == "regression"


def test_exposed_tool_without_a_prompt_is_not_blamed_on_a_tool_hidden_issue():
    r = blocked_result(stdout="model answered in prose", events=(ENTRY_EXPOSED,))
    t = triage_for(r, checks_248())
    assert t["kind"] == "unexplained" and "not #248" in t["note"] and "exposed_tool_count=1" in t["note"]


def test_issue_without_the_tool_hidden_symptom_keeps_the_old_regression_rule():
    r = blocked_result(stdout="model answered in prose", events=(ENTRY_EXPOSED,))
    assert triage_for(r, checks_248(symptom=""))["kind"] == "regression"


def test_exposure_falls_back_to_tool_schema_count_and_ignores_side_calls():
    r = fake_result()
    r.key_events = [{"event": "llm.call.completed", "purpose": "freshness_classify_fallback"},
                    {"event": "llm.call.completed", "purpose": "entry", "tool_schema_count": 2}]
    assert exposed_tools(r) == 2
    r.key_events = [{"event": "policy.applied", "outcome": "ALLOW"}]
    assert exposed_tools(r) is None and policy_block(r) is None


def test_report_markdown_and_compare_name_the_policy_block():
    r = blocked_result()
    report = build_report(checks_248(), [r], env={"openminion": "0.1.14"}, outcomes={}, diag_info=None,
                          upstream_history=[], no_model=True, redact=Redactor())
    md = render_markdown(report)
    assert "policy confirmation: lookup_order (Risk: write)" in md and "REGRESSION" not in md
    old = {"status": "pass", "triage": None}
    new = {"status": "fail", "triage": report["steps"][0]["triage"]}
    assert _note({"status": "fail", "triage": None}, new) == "stopped at a policy confirmation"
    assert _note(old, new) == "regression"  # the step itself did pass before; that stays visible


def test_check_file_symptom_is_parsed_and_validated():
    base = {"step": [{"id": "s", "command": ["x"], "assert": [{"kind": "exit_code", "equals": 0}]}]}
    cf = parse_checks({**base, "known": [{"ref": "#1", "url": "u", "symptom": "tool_hidden"}]})
    assert cf.known["#1"].symptom == "tool_hidden"
    with pytest.raises(CheckFileError, match="unknown symptom"):
        parse_checks({**base, "known": [{"ref": "#1", "url": "u", "symptom": "sad"}]})


def test_shipped_check_file_marks_248_as_tool_hidden():
    from pathlib import Path

    from smokejack.checks import load_checks

    cf = load_checks(Path(__file__).resolve().parents[1] / "checks" / "openminion.toml")
    assert cf.known["#248"].symptom == "tool_hidden"
