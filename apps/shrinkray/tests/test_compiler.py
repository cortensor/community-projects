"""Tests for deterministic policy synthesis and monotonic preservation."""

from __future__ import annotations

import json

from shrinkray.compiler import ToolRiskInfo, compile_policy, tighten_tool_policy, valid_exact_tool_name
from shrinkray.trace import aggregate_observations
from tests.helpers import invocation


def observed(*items):
    return aggregate_observations(list(items))


def test_close_bracket_rejected():
    assert not valid_exact_tool_name("bad]tool")
    assert not valid_exact_tool_name("bad*tool")
    assert valid_exact_tool_name("good_tool")


def test_invalid_observed_name_skipped_with_warning():
    result = compile_policy(
        base_config={},
        inventory=[ToolRiskInfo("read_repo_file", "read")],
        observed=observed(invocation("bad]tool", risk_class="write")),
    )
    assert all(rule.tool_name != "bad]tool" for rule in result.rules)
    assert any("not a valid exact rule target" in warning for warning in result.warnings)


def test_base_block_rule_for_tool_outside_inventory_kept_verbatim():
    base = {"action_policy": {"rules": [{"match": {"tool_name": "external_tool", "min_risk_class": ""}, "mode": "block"}]}}
    result = compile_policy(
        base_config=base,
        inventory=[ToolRiskInfo("read_repo_file", "read")],
        observed=observed(invocation("read_repo_file")),
    )
    rules = result.candidate["action_policy"]["rules"]
    assert {"match": {"tool_name": "external_tool", "min_risk_class": ""}, "mode": "block"} in rules


def test_base_block_on_inventory_tool_not_weakened_by_observation():
    base = {"action_policy": {"rules": [{"match": {"tool_name": "read_repo_file", "min_risk_class": ""}, "mode": "block"}]}}
    result = compile_policy(
        base_config=base,
        inventory=[ToolRiskInfo("read_repo_file", "read")],
        observed=observed(invocation("read_repo_file")),
    )
    modes = [rule["mode"] for rule in result.candidate["action_policy"]["rules"] if rule["match"]["tool_name"] == "read_repo_file"]
    assert modes == ["block"]


def test_base_allow_read_only_false_preserved():
    base = {"action_policy": {"allow_read_only_without_prompt": False}}
    result = compile_policy(
        base_config=base,
        inventory=[ToolRiskInfo("read_repo_file", "read")],
        observed=observed(invocation("read_repo_file")),
    )
    assert result.candidate["action_policy"]["allow_read_only_without_prompt"] is False


def test_conflicting_inventory_and_observed_risk_uses_max_with_warning():
    inv = invocation("mixed_tool", risk_class="read")
    inv.risk_spec = {"risk_class": "read"}
    result = compile_policy(
        base_config={},
        inventory=[ToolRiskInfo("mixed_tool", "write")],
        observed=observed(inv),
    )
    rule = next(rule for rule in result.rules if rule.tool_name == "mixed_tool")
    assert rule.mode == "ask"
    assert any("risk mismatch" in warning for warning in result.warnings)


def test_unknown_risk_is_never_auto():
    inv = invocation("mystery_tool", risk_class="read")
    inv.risk_spec = {}
    result = compile_policy(
        base_config={},
        inventory=[],
        observed=observed(inv),
    )
    rule = next(rule for rule in result.rules if rule.tool_name == "mystery_tool")
    assert rule.mode == "ask"
    assert any("empty or unknown" in warning for warning in result.warnings)


def test_monotonic_upgrade_when_base_prompts_for_reads():
    base = {"action_policy": {"mode": "auto", "default_action": "require_confirm", "allow_read_only_without_prompt": False, "rules": []}}
    result = compile_policy(
        base_config=base,
        inventory=[ToolRiskInfo("read_repo_file", "read")],
        observed=observed(invocation("read_repo_file")),
    )
    rule = next(rule for rule in result.rules if rule.tool_name == "read_repo_file")
    assert rule.mode == "ask"
    assert any("monotonicity upgrade" in warning for warning in result.warnings)


def test_non_rule_action_policy_keys_and_budgets_preserved_or_tightened():
    base = {
        "action_policy": {"affirmative_tokens": ["aye"], "negative_tokens": ["nay"]},
        "security": {"tool_policy": {"max_calls_per_run": 100, "max_calls_per_tool": 50, "custom": 7}},
    }
    inv = invocation("read_repo_file")
    result = compile_policy(
        base_config=base,
        inventory=[ToolRiskInfo("read_repo_file", "read")],
        observed=observed(inv),
    )
    assert result.candidate["action_policy"]["affirmative_tokens"] == ["aye"]
    assert result.candidate["action_policy"]["negative_tokens"] == ["nay"]
    assert result.candidate["security"]["tool_policy"]["custom"] == 7
    assert result.candidate["security"]["tool_policy"]["max_calls_per_run"] < 100


def test_agent_scoped_compile_writes_only_scoped_action_policy():
    result = compile_policy(
        base_config={},
        inventory=[ToolRiskInfo("read_repo_file", "read")],
        observed=observed(invocation("read_repo_file")),
        agent_id="dev-agent",
    )
    assert "action_policy" not in result.candidate
    scoped = result.candidate["agents"]["dev-agent"]["action_policy"]
    assert scoped["mode"] == "ask"
    assert scoped["rules"]


def test_majority_historical_deny_stays_block():
    denied = invocation(
        "write_audit_note",
        risk_class="write",
        final="deny",
        decisions=["deny", "deny", "allow"],
    )
    result = compile_policy(
        base_config={},
        inventory=[ToolRiskInfo("write_audit_note", "write")],
        observed=observed(denied),
    )
    rule = next(rule for rule in result.rules if rule.tool_name == "write_audit_note")
    assert rule.mode == "block"


def test_tighten_tool_policy_without_observations_preserves_budgets():
    base = {"max_calls_per_run": 160, "max_calls_per_tool": 80, "custom": 3}
    tightened, rationale = tighten_tool_policy(base, [])
    assert tightened == base
    assert rationale == []
