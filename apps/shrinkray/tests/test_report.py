"""Truthful scorecard tests using verdicts from real PolicyCtl evaluation."""

from __future__ import annotations

import json

from shrinkray.cli import demo_inventory, main as cli_main
from shrinkray.compiler import compile_policy
from shrinkray.replay import build_risk_registry, evaluate_verdicts, load_candidate_action_policy, run_replay
from shrinkray.report import build_scorecard
from shrinkray.trace import aggregate_observations
from tests.helpers import invocation, make_policy_db


def demo_invocations():
    inventory = {item.name: item for item in demo_inventory()}
    invocations = []
    for idx, name in enumerate(["list_repo_files", "read_repo_file", "check_docstrings"]):
        item = invocation(name, invocation_id=f"i{idx}", args={})
        item.risk_spec = inventory[name].risk_spec
        invocations.append(item)
    write = invocation(
        "write_audit_note",
        risk_class="write",
        final="allow",
        decisions=["require_confirm", "allow"],
        invocation_id="i3",
        args={"path": "AUDIT.md", "content": "x"},
    )
    write.risk_spec = inventory["write_audit_note"].risk_spec
    invocations.append(write)
    return invocations


def demo_base():
    return {"action_policy": {"mode": "auto", "default_action": "require_confirm", "allow_read_only_without_prompt": True, "rules": []}}


def test_demo_shaped_scorecard_before_7_unblocked_after_4_unblocked_3_denied():
    inventory = demo_inventory()
    invocations = demo_invocations()
    observed = aggregate_observations(invocations)
    base = demo_base()
    compiled = compile_policy(base_config=base, inventory=inventory, observed=observed)
    registry = build_risk_registry(inventory, invocations)
    base_verdicts = evaluate_verdicts(base, inventory, registry)
    candidate_verdicts = evaluate_verdicts(compiled.candidate, inventory, registry)
    report = run_replay(compiled.candidate, inventory, invocations)
    card = build_scorecard(
        base_verdicts,
        candidate_verdicts,
        report,
        compiled.rules,
        compiled.warnings,
        base_rule_count=0,
        candidate_rule_count=len(compiled.rules),
    )
    assert card.before["unblocked"] == 7
    assert card.before["deny"] == 0
    assert card.after["unblocked"] == 4
    assert card.after["deny"] == 3
    assert card.before["allow"] == 3
    assert card.before["require_confirm"] == 4


def test_verify_scores_supplied_candidate_and_tampered_candidate_fails(tmp_path):
    inventory = demo_inventory()
    invocations = demo_invocations()
    observed = aggregate_observations(invocations)
    base = demo_base()
    compiled = compile_policy(base_config=base, inventory=inventory, observed=observed)
    # Write enough ledger evidence for CLI verify; compatibility comes from the rows,
    # while the rules under test come only from the supplied candidate file.
    rows = []
    specs = {item.name: item.risk_spec for item in inventory}
    for idx, inv in enumerate(invocations):
        rows.append({
            "tool": inv.tool,
            "invocation_id": inv.invocation_id,
            "decision": "allow",
            "risk_spec": specs[inv.tool],
            "invocation_hash": inv.invocation_hash,
        })
    db = tmp_path / "policy.db"
    make_policy_db(db, rows)
    config = tmp_path / "agents.json"
    config.write_text(json.dumps(base))
    good = tmp_path / "candidate.json"
    good.write_text(json.dumps(compiled.candidate))
    common = [
        "--policy-db", str(db),
        "--config", str(config),
        "--report-md", str(tmp_path / "report.md"),
        "--report-json", str(tmp_path / "report.json"),
        "--allow-unmatched-args",
    ]
    assert cli_main(["verify", "--candidate", str(good), *common]) == 0

    tampered = json.loads(good.read_text())
    tampered["action_policy"]["rules"] = [
        rule for rule in tampered["action_policy"]["rules"]
        if rule["match"]["tool_name"] != "run_shell_command"
    ]
    bad = tmp_path / "tampered.json"
    bad.write_text(json.dumps(tampered))
    assert cli_main(["verify", "--candidate", str(bad), *common]) == 1
    payload = json.loads((tmp_path / "report.json").read_text())
    assert payload["before"]["unblocked"] == 7
    assert payload["after"]["unblocked"] >= 5
