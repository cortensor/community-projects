"""Automated verification tests for SentinelGate + OpenMinion 0.1 SDK."""

from __future__ import annotations

from pathlib import Path

from sentinelgate.engine import SentinelGateEngine
from sentinelgate.scanners import (
    compute_deterministic_risk,
    scan_code_and_iac,
    scan_migrations,
    scan_secrets,
)
from sentinelgate.scenarios import SCENARIOS_BY_ID


def test_deterministic_scanners_catch_all_hazards() -> None:
    leak_payload = SCENARIOS_BY_ID["supply_chain_leak"]["payload"]
    secrets = scan_secrets(leak_payload)
    code_iac = scan_code_and_iac(leak_payload)
    assert len(secrets) >= 1
    assert len(code_iac) >= 3
    score, decision = compute_deterministic_risk(secrets + code_iac)
    assert score >= 70
    assert decision == "BLOCK"


def test_migration_scanner_requires_human_approval() -> None:
    mig_payload = SCENARIOS_BY_ID["prod_migration_gate"]["payload"]
    migs = scan_migrations(mig_payload)
    assert len(migs) >= 2
    score, decision = compute_deterministic_risk(migs)
    assert decision == "REQUIRE_HUMAN_APPROVAL"
    assert 25 <= score < 70


def test_clean_release_approves_with_zero_findings() -> None:
    clean_payload = SCENARIOS_BY_ID["clean_release"]["payload"]
    findings = (
        scan_secrets(clean_payload)
        + scan_code_and_iac(clean_payload)
        + scan_migrations(clean_payload)
    )
    assert findings == []
    score, decision = compute_deterministic_risk(findings)
    assert score == 0
    assert decision == "APPROVE"


def test_openminion_engine_approval_allow_and_deny(tmp_path: Path) -> None:
    engine = SentinelGateEngine(data_root=tmp_path)
    payload = SCENARIOS_BY_ID["prod_migration_gate"]["payload"]

    # 1. allow_once should stage the WRITE_SAFE remediation patch
    res_allow = engine.run_audit(
        payload,
        scenario_id="prod_migration_gate",
        approval_policy="allow_once",
    )
    assert res_allow.verdict.decision == "REQUIRE_HUMAN_APPROVAL"
    assert res_allow.remediation_patch is not None
    assert any(a.status == "allow_once" for a in res_allow.approval_history)
    assert "APIRuntime" in res_allow.openminion_primitives_used
    assert "subagent()" in res_allow.openminion_primitives_used

    # 2. deny must block staging the WRITE_SAFE remediation patch
    res_deny = engine.run_audit(
        payload,
        scenario_id="prod_migration_gate",
        approval_policy="deny",
    )
    assert res_deny.remediation_patch is None
    assert any(a.status == "deny" for a in res_deny.approval_history)
