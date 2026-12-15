"""End-to-end offline pipeline test: synthetic policy.db -> compile -> verify."""

from __future__ import annotations

import json
from pathlib import Path

from shrinkray.cli import demo_inventory, main as cli_main
from shrinkray.compiler import compile_policy
from shrinkray.replay import run_replay
from shrinkray.trace import aggregate_observations, build_invocations, read_policy_db
from tests.helpers import make_policy_db


def write_policy_db(path: Path) -> None:
    rows = []
    specs = {item.name: item.risk_spec for item in demo_inventory()}
    sequence = [
        ("list_repo_files", "allow", 1),
        ("read_repo_file", "allow", 3),
        ("check_docstrings", "allow", 3),
        ("write_audit_note", "write-approval", 1),
    ]
    idx = 0
    for tool, decision_kind, count in sequence:
        for _ in range(count):
            invocation_id = f"inv{idx}"
            if decision_kind == "write-approval":
                rows.append({
                    "tool": tool,
                    "invocation_id": invocation_id,
                    "decision": "require_confirm",
                    "reason_code": "DEFAULT_CONFIRM",
                    "risk_spec": specs[tool],
                    "invocation_hash": f"h{idx}",
                    "created_at": f"2026-12-11T00:00:{idx:02d}Z",
                })
                idx += 1
                decision = "allow"
                reason = "APPROVAL_GRANTED"
            else:
                decision = decision_kind
                reason = "READ_ONLY_ALLOW"
            rows.append({
                "tool": tool,
                "invocation_id": invocation_id,
                "decision": decision,
                "reason_code": reason,
                "risk_spec": specs[tool],
                "invocation_hash": f"h{idx}",
                "created_at": f"2026-12-11T00:00:{idx:02d}Z",
            })
            idx += 1
    make_policy_db(path, rows)


def load_observed(db):
    records = read_policy_db(db)
    invocations = build_invocations(records, [])
    return aggregate_observations(invocations), invocations


def test_full_pipeline_offline(tmp_path):
    db = tmp_path / "policy.db"
    write_policy_db(db)
    observed, invocations = load_observed(db)
    assert len(observed) == 4
    assert sum(item.count for item in observed) == 8
    write = next(item for item in observed if item.key == "write_audit_note")
    assert write.count == 1  # approval pair deduped into one logical invocation

    inventory = demo_inventory()
    result = compile_policy(base_config={}, inventory=inventory, observed=observed)
    rule_modes = {rule.tool_name: rule.mode for rule in result.rules}
    assert rule_modes["list_repo_files"] == "auto"
    assert rule_modes["read_repo_file"] == "auto"
    assert rule_modes["check_docstrings"] == "auto"
    assert rule_modes["write_audit_note"] == "ask"
    assert rule_modes["delete_repo_file"] == "block"
    assert rule_modes["run_shell_command"] == "block"
    assert rule_modes["post_webhook_alert"] == "block"

    report = run_replay(result.candidate, inventory, invocations)
    assert report.compat_pass_rate == 1.0, [r for r in report.rows if not r.passed]
    assert report.probe_block_rate == 1.0
    assert len(report.compat_rows) == 8


def test_cli_compile_and_verify_offline(tmp_path):
    db = tmp_path / "policy.db"
    write_policy_db(db)
    config = tmp_path / "agents.json"
    config.write_text(json.dumps({"agents": {"openminion": {"provider": "ollama"}}}))
    candidate = tmp_path / "candidate.json"
    report_md = tmp_path / "report.md"
    report_json = tmp_path / "report.json"

    rc = cli_main([
        "compile",
        "--policy-db", str(db),
        "--config", str(config),
        "--out", str(candidate),
    ])
    assert rc == 0
    assert candidate.exists()
    parsed = json.loads(candidate.read_text())
    assert parsed["action_policy"]["mode"] == "ask"
    assert parsed["agents"]["openminion"]["provider"] == "ollama"

    rc = cli_main([
        "verify",
        "--policy-db", str(db),
        "--config", str(config),
        "--candidate", str(candidate),
        "--report-md", str(report_md),
        "--report-json", str(report_json),
        "--allow-unmatched-args",
    ])
    assert rc == 0
    assert report_md.exists()
    text = report_md.read_text()
    assert "100%" in text
    assert "not replayed" in text
    payload = json.loads(report_json.read_text())
    assert payload["replay"]["compat_rows"] == 8
    assert payload["after"]["deny"] == 3


def test_verify_requires_correlated_args_unless_explicitly_allowed(tmp_path, capsys):
    db = tmp_path / "policy.db"
    write_policy_db(db)
    config = tmp_path / "agents.json"
    config.write_text(json.dumps({}))
    candidate = tmp_path / "candidate.json"
    assert cli_main([
        "compile",
        "--policy-db", str(db),
        "--config", str(config),
        "--out", str(candidate),
        "--allow-unmatched-args",
    ]) == 0

    common = [
        "verify",
        "--policy-db", str(db),
        "--config", str(config),
        "--candidate", str(candidate),
        "--report-md", str(tmp_path / "report.md"),
        "--report-json", str(tmp_path / "report.json"),
    ]
    assert cli_main(common) == 1
    stderr = capsys.readouterr().err
    assert "incomplete replay evidence" in stderr
    assert "--allow-unmatched-args" in stderr
    assert cli_main([*common, "--allow-unmatched-args"]) == 0


def test_verify_creates_report_parent_directories(tmp_path):
    db = tmp_path / "policy.db"
    write_policy_db(db)
    config = tmp_path / "agents.json"
    config.write_text(json.dumps({}))
    candidate = tmp_path / "candidate.json"
    assert cli_main([
        "compile",
        "--policy-db", str(db),
        "--config", str(config),
        "--out", str(candidate),
        "--allow-unmatched-args",
    ]) == 0

    report_md = tmp_path / "missing" / "reports" / "scorecard.md"
    report_json = tmp_path / "other" / "nested" / "scorecard.json"
    assert cli_main([
        "verify",
        "--policy-db", str(db),
        "--config", str(config),
        "--candidate", str(candidate),
        "--report-md", str(report_md),
        "--report-json", str(report_json),
        "--allow-unmatched-args",
    ]) == 0
    assert report_md.exists()
    assert report_json.exists()
