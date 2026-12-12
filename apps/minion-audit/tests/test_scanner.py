"""Unit tests for MinionAudit deterministic AST & config scanner (OM001..OM012)."""

from __future__ import annotations

import json
from pathlib import Path

from minion_audit.cli import main as cli_main
from minion_audit.configs import build_portable_config
from minion_audit.scanner import scan_repository

SAMPLE_REPO = Path(__file__).resolve().parents[1] / "examples" / "sample_agent_repo"


def test_sample_repo_triggers_all_expected_rules() -> None:
    report = scan_repository(SAMPLE_REPO)
    rule_ids = {f.rule_id for f in report.findings}
    expected = {
        "OM001",
        "OM002",
        "OM003",
        "OM004",
        "OM005",
        "OM006",
        "OM007",
        "OM008",
        "OM009",
        "OM010",
        "OM011",
        "OM012",
    }
    assert expected.issubset(rule_ids), f"Missing rules: {expected - rule_ids}"
    assert report.severity_counts["CRITICAL"] >= 1
    assert report.severity_counts["HIGH"] >= 5
    assert report.readiness_score == 0


def test_clean_repo_scores_100(tmp_path: Path) -> None:
    (tmp_path / "clean_agent.py").write_text(
        '''
from pydantic import BaseModel
from openminion import Agent, tool

class Out(BaseModel):
    ok: bool

@tool(min_scope="READ_ONLY", idempotent=True)
def list_items() -> str:
    return "[]"

def build():
    return Agent(
        instructions="Return JSON matching Out(ok).",
        tools=[list_items],
        forced_tools=["list_items"],
        output_type=Out,
    )
''',
        encoding="utf-8",
    )
    cfg = build_portable_config("cortensor-portal", agent_id="auditor")
    (tmp_path / "agents.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "clean"\ndependencies = ["openminion==0.1.26"]\n',
        encoding="utf-8",
    )

    report = scan_repository(tmp_path)
    assert report.findings == []
    assert report.readiness_score == 100


def test_secret_redaction_never_exposes_raw_key(tmp_path: Path) -> None:
    fake_secret = "sk-proj-AAAABBBBCCCCDDDDEEEEFFFF11112222"
    (tmp_path / "leak.py").write_text(f'KEY = "{fake_secret}"\n', encoding="utf-8")
    report = scan_repository(tmp_path)
    assert len(report.findings) == 1
    assert report.findings[0].rule_id == "OM006"
    assert fake_secret not in report.findings[0].evidence


def test_cli_scan_and_init_config(tmp_path: Path, capsys) -> None:
    out_cfg = tmp_path / "cortensor.agents.json"
    assert cli_main(["init-config", "--provider", "cortensor-portal", "--out", str(out_cfg)]) == 0
    assert out_cfg.is_file()
    parsed = json.loads(out_cfg.read_text(encoding="utf-8"))
    assert parsed["agents"]["auditor"]["provider"] == "openai"
    assert parsed["providers"]["openai"]["api_key"] == ""
    assert parsed["providers"]["openai"]["api_key_env"] == "CORTENSOR_API_KEY"
    capsys.readouterr()

    assert cli_main(["scan", str(SAMPLE_REPO), "--json"]) == 0
    captured = capsys.readouterr()
    scan_json = json.loads(captured.out)
    assert scan_json["target"] == "sample_agent_repo"
    assert len(scan_json["findings"]) >= 12


def test_dogfood_own_production_modules_score_100() -> None:
    pkg_dir = Path(__file__).resolve().parents[1] / "src" / "minion_audit"
    for mod in ("agent_runner.py", "tools.py", "scanner.py", "configs.py", "cli.py", "models.py"):
        report = scan_repository(pkg_dir / mod)
        assert report.findings == [], f"Unexpected findings in {mod}: {report.findings}"
        assert report.readiness_score == 100
