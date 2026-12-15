from pathlib import Path
from proof_auditor.rules import scan_workspace
from proof_auditor.schemas import Severity


def test_clean_workspace_passes(tmp_path: Path) -> None:
    (tmp_path / "agent.py").write_text(
        'import os\nENDPOINT = "http://127.0.0.1:5010/api/v1/completions"\n',
        encoding="utf-8",
    )
    card = scan_workspace(tmp_path)
    assert card.files_scanned == 1
    assert card.score == 100
    assert card.passed is True
    assert card.findings == []


def test_detects_secret_and_redacts_evidence(tmp_path: Path) -> None:
    fake_key = "sk-" + "A1b2C3d4E5f6G7h8I9j0"
    (tmp_path / "config.env").write_text(f"API_KEY={fake_key}\n", encoding="utf-8")
    card = scan_workspace(tmp_path)
    assert card.passed is False
    assert card.score == 65
    assert len(card.findings) == 1
    assert card.findings[0].rule_id == "PA-SEC-001"
    assert card.findings[0].severity == Severity.CRITICAL
    assert fake_key not in card.findings[0].evidence


def test_detects_shell_true_and_remote_http_router(tmp_path: Path) -> None:
    (tmp_path / "tool.py").write_text(
        'import subprocess\n'
        'ROUTER = "http://node.example.com:5010/api/v1/completions"\n'
        'subprocess.run("dir", shell=True)\n',
        encoding="utf-8",
    )
    card = scan_workspace(tmp_path)
    ids = {f.rule_id for f in card.findings}
    assert ids == {"PA-PERM-001", "PA-CORT-001"}
    assert card.score == 70
    assert card.passed is True
