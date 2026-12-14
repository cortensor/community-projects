"""Unit tests for issue ingestion and workspace-confined repo verification tools."""

from __future__ import annotations

from pathlib import Path

import pytest

from minion_triage.github_ingest import (
    extract_candidate_files,
    extract_candidate_symbols,
    is_github_issue_url,
    load_issue_from_file,
    parse_github_issue_url,
)
from minion_triage.repo_tools import (
    build_repo_tools,
    list_repo_files,
    read_bounded_excerpt,
    resolve_confined_path,
    verify_file_and_symbol,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_REPO = PROJECT_ROOT / "fixtures" / "sample-repo"
ISSUES_DIR = PROJECT_ROOT / "fixtures" / "issues"


def test_parse_github_issue_url() -> None:
    assert is_github_issue_url("https://github.com/openminion/openminion/issues/236")
    owner, repo, number = parse_github_issue_url(
        "https://github.com/openminion/openminion/issues/236#issuecomment-1"
    )
    assert (owner, repo, number) == ("openminion", "openminion", 236)

    with pytest.raises(ValueError, match="Unsupported GitHub issue URL"):
        parse_github_issue_url("https://example.com/not-a-github-issue")


def test_load_local_issue_fixture_extracts_files_and_symbols() -> None:
    issue = load_issue_from_file(ISSUES_DIR / "issue_proration_zero_days.json")
    assert issue.number == 418
    assert "src/billing/proration.py" in issue.candidate_files
    assert "src/billing/legacy_tax.py" in issue.candidate_files
    assert "summarize_invoice_line" in issue.candidate_symbols


def test_extract_candidates_ignores_urls_and_primitives() -> None:
    text = (
        "See https://github.com/foo/bar/issues/1 and `src/web/cart.ts` "
        "calling `applyCoupons` with `true` and `none`."
    )
    assert extract_candidate_files(text) == ["src/web/cart.ts"]
    assert extract_candidate_symbols(text) == ["applyCoupons"]


def test_resolve_confined_path_blocks_traversal() -> None:
    with pytest.raises(ValueError, match="escapes workspace root"):
        resolve_confined_path(SAMPLE_REPO, "../../outside.txt")


def test_verify_file_and_symbol_detects_verified_and_stale() -> None:
    hit = verify_file_and_symbol(
        SAMPLE_REPO,
        "src/billing/proration.py",
        symbol="calculate_prorated_credit,summarize_invoice_line",
    )
    assert hit["exists"] is True
    assert hit["status"] == "verified"
    assert any("calculate_prorated_credit@L" in s for s in hit["matched_symbols"])

    miss = verify_file_and_symbol(SAMPLE_REPO, "src/billing/legacy_tax.py")
    assert miss["exists"] is False
    assert miss["status"] == "stale_or_missing"

    escaped = verify_file_and_symbol(SAMPLE_REPO, "../../../etc/passwd")
    assert escaped["status"] == "outside_workspace"


def test_read_bounded_excerpt_and_list_files() -> None:
    files = list_repo_files(SAMPLE_REPO)
    assert "src/billing/proration.py" in files
    assert "src/web/cart.ts" in files

    excerpt = read_bounded_excerpt(SAMPLE_REPO, "src/billing/proration.py", 1, 25)
    assert excerpt["ok"] is True
    assert "calculate_prorated_credit" in excerpt["excerpt"]


def test_repo_tools_declare_openminion_policy_scopes(tmp_path: Path) -> None:
    suite = build_repo_tools(SAMPLE_REPO, tmp_path)
    assert suite.inspect_repo_tree.tool_decl.min_scope == "READ_ONLY"
    assert suite.inspect_repo_tree.tool_decl.idempotent is True
    assert suite.verify_file_reference.tool_decl.min_scope == "READ_ONLY"
    assert suite.read_code_excerpt.tool_decl.min_scope == "READ_ONLY"
    # write_test_stub deliberately leaves min_scope unset (default WRITE_SAFE) so ActionPolicy gates it
    assert suite.write_test_stub.tool_decl.min_scope is None
    assert suite.write_test_stub.tool_decl.idempotent is False


def test_has_real_api_key_ignores_placeholder_values(monkeypatch: pytest.MonkeyPatch) -> None:
    from minion_triage.runtime_config import has_real_api_key

    monkeypatch.setenv("TEST_KEY_PLACEHOLDER", "your-sk-key-here")
    assert has_real_api_key("TEST_KEY_PLACEHOLDER") is False

    monkeypatch.setenv("TEST_KEY_REAL", "AIzaSyD-RealKeyValue123456789")
    assert has_real_api_key("TEST_KEY_REAL") is True


def test_read_bounded_excerpt_blocks_path_traversal_cleanly() -> None:
    res = read_bounded_excerpt(SAMPLE_REPO, "../../outside.txt")
    assert res["ok"] is False
    assert "escapes workspace root" in res["error"]


def test_workflow_rejects_missing_repo_directory(tmp_path: Path) -> None:
    from minion_triage.workflow import MinionTriageWorkflow, WorkflowOptions

    options = WorkflowOptions(
        issue_source=str(ISSUES_DIR / "issue_proration_zero_days.json"),
        repo_root=tmp_path / "missing-repo",
        output_dir=tmp_path / "out",
        provider="local-replay",
    )
    with pytest.raises(FileNotFoundError, match="Target repository directory not found"):
        MinionTriageWorkflow(options).run()


def test_cli_rejects_placeholder_api_key_and_unknown_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from typer.testing import CliRunner

    from minion_triage.cli import app

    runner = CliRunner()
    bad_provider = runner.invoke(
        app,
        [
            "run",
            str(ISSUES_DIR / "issue_proration_zero_days.json"),
            "--repo",
            str(SAMPLE_REPO),
            "--provider",
            "unknown-xyz",
        ],
    )
    assert bad_provider.exit_code == 2
    assert "Invalid provider" in bad_provider.output

    monkeypatch.setenv("GEMINI_API_KEY", "your_gemini_key_here")
    placeholder_key = runner.invoke(
        app,
        [
            "run",
            str(ISSUES_DIR / "issue_proration_zero_days.json"),
            "--repo",
            str(SAMPLE_REPO),
            "--provider",
            "gemini",
        ],
    )
    assert placeholder_key.exit_code == 2
    assert "Missing API key" in placeholder_key.output

