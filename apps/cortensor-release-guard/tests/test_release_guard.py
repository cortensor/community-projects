"""Automated test suite for Cortensor Release Guard (deterministic verifier + OpenMinion 0.1 runtime)."""

from __future__ import annotations

import json
from pathlib import Path

from release_guard.auditor import gate_exit_code, run_release_audit
from release_guard.cli import main as cli_main
from release_guard.config import build_runtime_config
from release_guard.models import (
    AuditClaim,
    AuditReport,
    AuditVerdict,
    VerificationStatus,
)
from release_guard.verifier import index_repository, verify_audit_report


def _make_sample_repo(root: Path) -> Path:
    (root / "src").mkdir(parents=True, exist_ok=True)
    (root / "src" / "app.py").write_text(
        "import argparse\n\n"
        "class ReleaseEngine:\n"
        "    def publish(self) -> str:\n"
        "        return 'ok'\n\n"
        "def build_cli():\n"
        "    p = argparse.ArgumentParser()\n"
        "    p.add_argument('--verbose', action='store_true')\n"
        "    return p\n",
        encoding="utf-8",
    )
    (root / "README.md").write_text("# Sample\nRun with `--verbose`.\n", encoding="utf-8")
    return root


def test_index_repository_extracts_files_ast_symbols_and_flags(tmp_path: Path) -> None:
    repo = _make_sample_repo(tmp_path / "repo")
    idx = index_repository(repo)
    assert idx.files["src/app.py"] == 10
    assert idx.files["README.md"] == 2
    assert {"ReleaseEngine", "ReleaseEngine.publish", "build_cli"} <= idx.symbols["src/app.py"]
    assert idx.cli_flags["src/app.py"] == {"--verbose"}
    assert idx.secret_hits == []


def test_verify_approves_grounded_claims_with_seal(tmp_path: Path) -> None:
    repo = _make_sample_repo(tmp_path / "repo")
    report = AuditReport(
        target_repo="repo",
        summary="Verified ReleaseEngine and --verbose flag.",
        proposed_verdict=AuditVerdict.PASS,
        release_tag="v1.0.0",
        claims=[
            AuditClaim(
                claim_id="C1",
                claim_type="symbol",
                file_path="src/app.py",
                symbol_name="ReleaseEngine.publish",
                start_line=3,
                end_line=5,
                statement="ReleaseEngine.publish exists in src/app.py",
            ),
            AuditClaim(
                claim_id="C2",
                claim_type="cli_flag",
                file_path="src/app.py",
                cli_flag="--verbose",
                statement="--verbose flag exists in CLI builder",
            ),
        ],
    )
    res = verify_audit_report(
        repo, report, provider="echo", model="echo", seal_approved=True, seal_token="seal-v1"
    )
    assert res.status == VerificationStatus.APPROVED
    assert res.verified_claims == 2
    assert res.failures == []
    assert res.seal_token == "seal-v1"


def test_verify_rejects_fabricated_cli_flag(tmp_path: Path) -> None:
    repo = _make_sample_repo(tmp_path / "repo")
    report = AuditReport(
        target_repo="repo",
        summary="Claims --dry-run exists.",
        proposed_verdict=AuditVerdict.PASS,
        claims=[
            AuditClaim(
                claim_id="C1",
                claim_type="cli_flag",
                file_path="src/app.py",
                cli_flag="--dry-run",
                statement="CLI supports --dry-run",
            )
        ],
    )
    res = verify_audit_report(repo, report, provider="echo", model="echo", seal_approved=True)
    assert res.status == VerificationStatus.REJECTED
    assert [f.code for f in res.failures] == ["MISSING_CLI_FLAG"]


def test_verify_rejects_missing_symbol(tmp_path: Path) -> None:
    repo = _make_sample_repo(tmp_path / "repo")
    report = AuditReport(
        target_repo="repo",
        summary="Claims nonexistent helper.",
        proposed_verdict=AuditVerdict.PASS,
        claims=[
            AuditClaim(
                claim_id="C1",
                claim_type="symbol",
                file_path="src/app.py",
                symbol_name="GhostClass",
                statement="GhostClass exists",
            )
        ],
    )
    res = verify_audit_report(repo, report, provider="echo", model="echo", seal_approved=True)
    assert res.status == VerificationStatus.REJECTED
    assert res.failures[0].code == "MISSING_SYMBOL"


def test_verify_rejects_missing_file(tmp_path: Path) -> None:
    repo = _make_sample_repo(tmp_path / "repo")
    report = AuditReport(
        target_repo="repo",
        summary="Missing doc",
        proposed_verdict=AuditVerdict.PASS,
        claims=[
            AuditClaim(
                claim_id="C1",
                claim_type="file",
                file_path="CHANGELOG.md",
                statement="CHANGELOG.md present",
            )
        ],
    )
    res = verify_audit_report(repo, report, provider="echo", model="echo", seal_approved=True)
    assert res.status == VerificationStatus.REJECTED
    assert res.failures[0].code == "MISSING_FILE"


def test_verify_rejects_path_traversal(tmp_path: Path) -> None:
    repo = _make_sample_repo(tmp_path / "repo")
    report = AuditReport(
        target_repo="repo",
        summary="Escape attempt",
        proposed_verdict=AuditVerdict.PASS,
        claims=[
            AuditClaim(
                claim_id="C1",
                claim_type="file",
                file_path="../secrets.env",
                statement="Outside file",
            )
        ],
    )
    res = verify_audit_report(repo, report, provider="echo", model="echo", seal_approved=True)
    assert res.status == VerificationStatus.REJECTED
    assert res.failures[0].code == "PATH_ESCAPE"


def test_verify_rejects_invalid_line_range(tmp_path: Path) -> None:
    repo = _make_sample_repo(tmp_path / "repo")
    report = AuditReport(
        target_repo="repo",
        summary="Bad lines",
        proposed_verdict=AuditVerdict.PASS,
        claims=[
            AuditClaim(
                claim_id="C1",
                claim_type="line_range",
                file_path="README.md",
                start_line=1,
                end_line=99,
                statement="Line range beyond EOF",
            )
        ],
    )
    res = verify_audit_report(repo, report, provider="echo", model="echo", seal_approved=True)
    assert res.status == VerificationStatus.REJECTED
    assert res.failures[0].code == "INVALID_LINE_RANGE"


def test_verify_rejects_ungrounded_empty_claims(tmp_path: Path) -> None:
    repo = _make_sample_repo(tmp_path / "repo")
    report = AuditReport(
        target_repo="repo",
        summary="Trust me it works.",
        proposed_verdict=AuditVerdict.PASS,
        claims=[],
    )
    res = verify_audit_report(repo, report, provider="echo", model="echo", seal_approved=True)
    assert res.status == VerificationStatus.REJECTED
    assert res.failures[0].code == "EMPTY_CLAIMS"


def test_verify_rejects_when_seal_denied(tmp_path: Path) -> None:
    repo = _make_sample_repo(tmp_path / "repo")
    report = AuditReport(
        target_repo="repo",
        summary="Valid code",
        proposed_verdict=AuditVerdict.PASS,
        claims=[
            AuditClaim(
                claim_id="C1",
                claim_type="file",
                file_path="README.md",
                statement="README exists",
            )
        ],
    )
    res = verify_audit_report(repo, report, provider="echo", model="echo", seal_approved=False)
    assert res.status == VerificationStatus.REJECTED
    assert res.failures[0].code == "APPROVAL_DENIED"


def test_verify_rejects_leaked_secret_pattern(tmp_path: Path) -> None:
    repo = _make_sample_repo(tmp_path / "repo")
    (repo / "leak.txt").write_text("TOKEN=sk-" + "A1B2C3D4E5" * 3, encoding="utf-8")
    report = AuditReport(
        target_repo="repo",
        summary="Contains secret",
        proposed_verdict=AuditVerdict.PASS,
        claims=[
            AuditClaim(
                claim_id="C1",
                claim_type="file",
                file_path="README.md",
                statement="README exists",
            )
        ],
    )
    res = verify_audit_report(repo, report, provider="echo", model="echo", seal_approved=True)
    assert res.status == VerificationStatus.REJECTED
    assert res.failures[0].code == "SECRET_PATTERN_FOUND"


def test_config_builder_profiles_have_zero_inline_secrets(tmp_path: Path) -> None:
    for prov, expected_url, expected_env in (
        ("ollama", "http://127.0.0.1:11434", None),
        ("cortensor-portal", "https://api.cortensor.app/v1", "CORTENSOR_API_KEY"),
        ("cortensor-router", "http://127.0.0.1:8080/api/v2/completions", "CORTENSOR_API_KEY"),
    ):
        home = tmp_path / f"home_{prov}"
        cfg_path = build_runtime_config(home_root=home, provider=prov)  # type: ignore[arg-type]
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
        assert raw["runtime"]["daemon_auto_start"] is False
        assert raw["runtime"]["process_mode"] == "embedded"
        if prov == "cortensor-portal":
            entry = raw["providers"]["openai"]
        elif prov == "cortensor-router":
            entry = raw["providers"]["cortensor"]
        else:
            entry = raw["providers"]["ollama"]
        assert entry["base_url"] == expected_url
        assert entry["api_key"] == ""
        if expected_env:
            assert entry["api_key_env"] == expected_env


def test_openminion_echo_e2e_approved_and_ledger_written(tmp_path: Path) -> None:
    repo = _make_sample_repo(tmp_path / "repo")
    home = tmp_path / "om_home"
    payload = AuditReport(
        target_repo="repo",
        summary="All checks passed.",
        proposed_verdict=AuditVerdict.PASS,
        release_tag="v1.0.0",
        claims=[
            AuditClaim(
                claim_id="C1",
                claim_type="symbol",
                file_path="src/app.py",
                symbol_name="build_cli",
                start_line=7,
                end_line=10,
                statement="build_cli defined cleanly",
            )
        ],
    ).model_dump_json()

    res = run_release_audit(repo, payload, home_root=home, provider="echo", approve_seal=True)
    assert res.status == VerificationStatus.APPROVED
    assert res.run_id is not None
    assert res.session_id is not None
    assert gate_exit_code(res) == 0

    ledger = home / ".openminion" / "audit_ledger.jsonl"
    assert ledger.exists()
    lines = ledger.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["status"] == "APPROVED"


def test_openminion_echo_e2e_blocks_hallucinated_flag(tmp_path: Path) -> None:
    repo = _make_sample_repo(tmp_path / "repo")
    home = tmp_path / "om_home"
    payload = AuditReport(
        target_repo="repo",
        summary="README claims --dry-run works.",
        proposed_verdict=AuditVerdict.PASS,
        claims=[
            AuditClaim(
                claim_id="C1",
                claim_type="cli_flag",
                file_path="src/app.py",
                cli_flag="--dry-run",
                statement="Hallucinated --dry-run flag",
            )
        ],
    ).model_dump_json()

    res = run_release_audit(repo, payload, home_root=home, provider="echo", approve_seal=True)
    assert res.status == VerificationStatus.REJECTED
    assert gate_exit_code(res) == 2
    assert [f.code for f in res.failures] == ["MISSING_CLI_FLAG"]


def test_cli_audit_exit_codes_with_echo(tmp_path: Path) -> None:
    repo = _make_sample_repo(tmp_path / "repo")
    home = tmp_path / "cli_home"
    payload = AuditReport(
        target_repo="repo",
        summary="Valid CLI smoke",
        proposed_verdict=AuditVerdict.PASS,
        claims=[
            AuditClaim(
                claim_id="C1",
                claim_type="cli_flag",
                file_path="src/app.py",
                cli_flag="--verbose",
                statement="--verbose verified",
            )
        ],
    ).model_dump_json()

    rc_ok = cli_main(
        [
            "audit",
            str(repo),
            "--provider",
            "echo",
            "--home-root",
            str(home),
            "--prompt",
            payload,
        ]
    )
    rc_deny = cli_main(
        [
            "audit",
            str(repo),
            "--provider",
            "echo",
            "--home-root",
            str(home),
            "--deny-seal",
            "--prompt",
            payload,
        ]
    )
    assert rc_ok == 0
    assert rc_deny == 2


def test_cli_audit_prompt_file(tmp_path: Path) -> None:
    repo = _make_sample_repo(tmp_path / "repo")
    home = tmp_path / "file_home"
    pfile = tmp_path / "prompt.json"
    pfile.write_text(
        AuditReport(
            target_repo="repo",
            summary="File prompt smoke",
            proposed_verdict=AuditVerdict.PASS,
            claims=[
                AuditClaim(
                    claim_id="C1",
                    claim_type="file",
                    file_path="README.md",
                    statement="README present",
                )
            ],
        ).model_dump_json(),
        encoding="utf-8",
    )
    rc = cli_main(
        [
            "audit",
            str(repo),
            "--provider",
            "echo",
            "--home-root",
            str(home),
            "--prompt-file",
            str(pfile),
        ]
    )
    assert rc == 0


def test_index_repository_skips_openminion_home_and_egg_info(tmp_path: Path) -> None:
    repo = _make_sample_repo(tmp_path / "repo")
    (repo / ".openminion_home" / ".openminion").mkdir(parents=True)
    (repo / ".openminion_home" / ".openminion" / "audit_ledger.jsonl").write_text(
        "TOKEN=sk-" + "ShouldBeIgnoredBySkipDirs12345" + "\n", encoding="utf-8"
    )
    (repo / "demo.egg-info").mkdir()
    (repo / "demo.egg-info" / "PKG-INFO").write_text("Name: demo\n", encoding="utf-8")

    idx = index_repository(repo)
    assert idx.secret_hits == []
    assert all(".openminion_home" not in k for k in idx.files)
    assert all("demo.egg-info" not in k for k in idx.files)


def test_bundled_sample_service_blocks_stale_readme_trap(tmp_path: Path) -> None:
    sample_dir = Path(__file__).resolve().parents[1] / "examples" / "sample_service"
    trap_prompt = sample_dir / "prompt_trap_hallucination.json"
    home = tmp_path / "trap_home"

    rc = cli_main(
        [
            "audit",
            str(sample_dir),
            "--provider",
            "echo",
            "--home-root",
            str(home),
            "--prompt-file",
            str(trap_prompt),
        ]
    )
    assert rc == 2


def test_bundled_sample_service_approves_grounded_release(tmp_path: Path) -> None:
    sample_dir = Path(__file__).resolve().parents[1] / "examples" / "sample_service"
    pass_prompt = sample_dir / "prompt_grounded_pass.json"
    home = tmp_path / "pass_home"

    rc = cli_main(
        [
            "audit",
            str(sample_dir),
            "--provider",
            "echo",
            "--home-root",
            str(home),
            "--prompt-file",
            str(pass_prompt),
        ]
    )
    assert rc == 0


def test_verify_ignores_cli_flag_mentioned_only_in_comment_or_docstring(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "cli.py").write_text(
        '"""CLI module (--dry-run was removed in v2)."""\n'
        "# Note: --legacy-mode is deprecated and gone\n"
        "import argparse\n"
        "def build():\n"
        "    p = argparse.ArgumentParser()\n"
        "    p.add_argument('--format')\n"
        "    return p\n",
        encoding="utf-8",
    )
    idx = index_repository(repo)
    assert idx.cli_flags["src/cli.py"] == {"--format"}
