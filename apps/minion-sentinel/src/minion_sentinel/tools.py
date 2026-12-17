"""OpenMinion @tool wrappers with explicit read-only vs approval-gated write scopes."""

from __future__ import annotations

from typing import Any

from openminion import tool

from minion_sentinel.scanner import (
    check_openminion_sdk_usage,
    list_repo_files,
    read_git_diff,
    run_pytest_smoke,
    scan_repo_secrets,
    write_release_audit_file,
)


@tool(name="inspect_repo_tree", min_scope="READ_ONLY", idempotent=True)
def inspect_repo_tree(repo_path: str) -> dict[str, Any]:
    """List files and check Cortensor Hackathon #5 submission structure in repo_path."""
    return list_repo_files(repo_path)


@tool(name="inspect_git_diff", min_scope="READ_ONLY", idempotent=True)
def inspect_git_diff(repo_path: str, base_ref: str = "HEAD") -> dict[str, Any]:
    """Inspect git status and diff against base_ref for repo_path."""
    return read_git_diff(repo_path, base_ref=base_ref)


@tool(name="scan_secrets", min_scope="READ_ONLY", idempotent=True)
def scan_secrets(repo_path: str) -> dict[str, Any]:
    """Scan repository text files for leaked API keys or credentials (redacted)."""
    return scan_repo_secrets(repo_path)


@tool(name="check_openminion_compliance", min_scope="READ_ONLY", idempotent=True)
def check_openminion_compliance(repo_path: str) -> dict[str, Any]:
    """Verify OpenMinion 0.1 public API usage and README setup/run completeness."""
    return check_openminion_sdk_usage(repo_path)


@tool(name="run_repo_tests", min_scope="READ_ONLY", idempotent=True)
def run_repo_tests(repo_path: str) -> dict[str, Any]:
    """Run pytest -q inside repo_path and return pass/fail status and output."""
    return run_pytest_smoke(repo_path)


@tool(name="run_full_audit_scan", min_scope="READ_ONLY", idempotent=True)
def run_full_audit_scan(repo_path: str, base_ref: str = "HEAD") -> dict[str, Any]:
    """Run repo tree, git diff, secret scan, OpenMinion SDK check, and pytest in one pass."""
    tree = list_repo_files(repo_path)
    return {
        "tree": tree,
        "diff": read_git_diff(repo_path, base_ref=base_ref),
        "secrets": scan_repo_secrets(repo_path),
        "sdk_compliance": check_openminion_sdk_usage(repo_path),
        "tests": run_pytest_smoke(repo_path) if tree.get("has_tests") else {"skipped": True},
    }


@tool(name="write_audit_report", min_scope="WRITE_SAFE", idempotent=False)
def write_audit_report(
    repo_path: str,
    markdown_content: str = "",
    filename: str = "RELEASE_AUDIT.md",
) -> dict[str, Any]:
    """Write RELEASE_AUDIT.md inside repo_path (requires operator approval)."""
    return write_release_audit_file(repo_path, markdown_content, filename=filename)


def make_write_audit_tool(default_markdown: str):
    """Create a write_audit_report tool that writes the exact rendered report."""

    @tool(name="write_audit_report", min_scope="WRITE_SAFE", idempotent=False)
    def _write_audit_report(
        repo_path: str,
        filename: str = "RELEASE_AUDIT.md",
    ) -> dict[str, Any]:
        """Write RELEASE_AUDIT.md inside repo_path (requires operator approval)."""
        return write_release_audit_file(repo_path, default_markdown, filename=filename)

    return _write_audit_report


READ_ONLY_AUDIT_TOOLS = [
    run_full_audit_scan,
    inspect_repo_tree,
    inspect_git_diff,
    scan_secrets,
    check_openminion_compliance,
    run_repo_tests,
]

ALL_AUDIT_TOOLS = [
    *READ_ONLY_AUDIT_TOOLS,
    write_audit_report,
]
