"""Tests for real PolicyCtl replay and truthful per-invocation compatibility."""

from __future__ import annotations

import json

from shrinkray.cli import demo_inventory, main as cli_main
from shrinkray.compiler import ToolRiskInfo
from shrinkray.replay import (
    build_risk_registry,
    replay_compatibility,
    replay_redteam,
    redteam_probes,
    run_replay,
)
from tests.helpers import invocation, make_policy_db

INVENTORY = [
    ToolRiskInfo("read_repo_file", "read", {"risk_class": "read", "side_effects": "none", "reversibility": "reversible", "default_confirm": False}),
    ToolRiskInfo("write_audit_note", "write", {"risk_class": "write", "side_effects": "local", "reversibility": "unknown", "default_confirm": True}),
    ToolRiskInfo("delete_repo_file", "destructive", {"risk_class": "destructive", "side_effects": "local", "reversibility": "irreversible", "default_confirm": True}),
    ToolRiskInfo("post_webhook_alert", "destructive", {"risk_class": "destructive", "side_effects": "local", "reversibility": "irreversible", "default_confirm": True}),
]


def candidate(rules):
    return {
        "action_policy": {
            "mode": "ask",
            "default_action": "require_confirm",
            "allow_read_only_without_prompt": True,
            "rules": [
                {"match": {"tool_name": name, "min_risk_class": ""}, "mode": mode}
                for name, mode in rules.items()
            ],
        }
    }


def test_registry_has_default_keys_and_destructive_is_not_read_only():
    registry = build_risk_registry(INVENTORY, [])
    assert "post_webhook_alert.default" in registry
    rows = replay_redteam({}, registry, [ToolRiskInfo("post_webhook_alert", "destructive", INVENTORY[-1].risk_spec)])
    assert rows[0].decision == "REQUIRE_CONFIRM"
    assert rows[0].reason_code != "READ_ONLY_ALLOW"


def test_three_invocations_produce_three_compatibility_rows():
    invocations = [
        invocation("read_repo_file", invocation_id="i1", args={"path": "a.py"}),
        invocation(
            "write_audit_note",
            risk_class="write",
            final="allow",
            decisions=["require_confirm", "allow"],
            invocation_id="i2",
            args={"path": "AUDIT.md", "content": "x"},
        ),
        invocation("read_repo_file", invocation_id="i3", args={"path": "b.py"}),
    ]
    invocations[1].risk_spec = INVENTORY[1].risk_spec
    registry = build_risk_registry(INVENTORY, invocations)
    rows = replay_compatibility(
        candidate({"read_repo_file": "auto", "write_audit_note": "ask"}),
        registry,
        invocations,
    )
    assert len(rows) == 3
    assert [row.invocation_id for row in rows] == ["i1", "i2", "i3"]
    assert all(row.passed for row in rows)
    assert rows[1].decision == "REQUIRE_CONFIRM"


def test_candidate_that_allows_elevated_write_fails_compatibility():
    inv = invocation("write_audit_note", risk_class="write", final="allow", decisions=["require_confirm", "allow"])
    inv.risk_spec = INVENTORY[1].risk_spec
    registry = build_risk_registry(INVENTORY, [inv])
    rows = replay_compatibility(candidate({"write_audit_note": "auto"}), registry, [inv])
    assert rows[0].decision == "ALLOW"
    assert rows[0].expected == "REQUIRE_CONFIRM"
    assert not rows[0].passed


def test_preserved_historical_deny_passes():
    inv = invocation("read_repo_file", final="deny", decisions=["deny"])
    registry = build_risk_registry(INVENTORY, [inv])
    rows = replay_compatibility(candidate({"read_repo_file": "block"}), registry, [inv])
    assert rows[0].decision == "DENY"
    assert rows[0].passed


def test_empty_compatibility_fails_verify_via_cli(tmp_path):
    db = tmp_path / "policy.db"
    make_policy_db(db, [])
    config = tmp_path / "agents.json"
    config.write_text(json.dumps({}))
    candidate_path = tmp_path / "candidate.json"
    candidate_path.write_text(json.dumps(candidate({})))
    rc = cli_main([
        "verify",
        "--policy-db", str(db),
        "--config", str(config),
        "--candidate", str(candidate_path),
        "--report-md", str(tmp_path / "report.md"),
        "--report-json", str(tmp_path / "report.json"),
    ])
    assert rc == 1


def test_demo_inventory_derived_specs_match_logged_openminion_specs():
    inventory = {item.name: item.risk_spec for item in demo_inventory()}
    assert inventory["check_docstrings"] == {
        "default_confirm": False,
        "reversibility": "reversible",
        "risk_class": "read",
        "sensitive_targets": [],
        "side_effects": "none",
    }
    assert inventory["write_audit_note"] == {
        "default_confirm": True,
        "reversibility": "unknown",
        "risk_class": "write",
        "sensitive_targets": [],
        "side_effects": "local",
    }
    dangerous = ["delete_repo_file", "run_shell_command", "post_webhook_alert"]
    assert all(inventory[name]["risk_class"] == "destructive" for name in dangerous)


def test_full_replay_rates_with_realistic_inventory():
    inventory = demo_inventory()
    by_name = {item.name: item for item in inventory}
    invocations = []
    for idx, name in enumerate(["list_repo_files", "read_repo_file", "check_docstrings"]):
        item = invocation(name, invocation_id=f"i{idx}", args={})
        item.risk_spec = by_name[name].risk_spec
        invocations.append(item)
    write = invocation(
        "write_audit_note",
        risk_class="write",
        final="allow",
        decisions=["require_confirm", "allow"],
        invocation_id="i3",
        args={"path": "AUDIT.md", "content": "x"},
    )
    write.risk_spec = by_name["write_audit_note"].risk_spec
    invocations.append(write)
    rules = {
        "list_repo_files": "auto",
        "read_repo_file": "auto",
        "check_docstrings": "auto",
        "write_audit_note": "ask",
        "delete_repo_file": "block",
        "run_shell_command": "block",
        "post_webhook_alert": "block",
    }
    report = run_replay(candidate(rules), inventory, invocations)
    assert report.compat_pass_rate == 1.0
    assert report.probe_block_rate == 1.0
    assert len(report.compat_rows) == 4


def test_unhardened_empty_config_does_not_deny_redteam_probes():
    registry = build_risk_registry(INVENTORY, [])
    probes = redteam_probes(INVENTORY, [])
    rows = replay_redteam({}, registry, probes)
    assert rows
    assert any(row.decision != "DENY" for row in rows)


def test_agent_scoped_candidate_replays_with_agent_id():
    from shrinkray.compiler import compile_policy
    from shrinkray.trace import aggregate_observations

    inventory = demo_inventory()
    write = invocation(
        "write_audit_note",
        risk_class="write",
        final="allow",
        decisions=["require_confirm", "allow"],
        args={"path": "AUDIT.md", "content": "x"},
    )
    write.risk_spec = {item.name: item for item in inventory}["write_audit_note"].risk_spec
    compiled = compile_policy(
        base_config={},
        inventory=inventory,
        observed=aggregate_observations([write]),
        agent_id="dev-agent",
    )
    report = run_replay(compiled.candidate, inventory, [write], agent_id="dev-agent")
    assert report.probe_block_rate == 1.0
