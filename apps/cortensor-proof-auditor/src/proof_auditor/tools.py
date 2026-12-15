"""OpenMinion 0.1.27 @tool definitions for Cortensor Proof Auditor.

Separates read-only inspection tools (dangerous=False, idempotent=True) from
write/export tools (dangerous=True) so OpenMinion's action_policy and
approval_callback enforce explicit permission boundaries.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from openminion import tool

from proof_auditor.rules import scan_workspace

REQUIRED_COMMUNITY_FILES = (
    "README.md",
    "STATUS.md",
    "RELEASE.md",
    "LICENSE.md",
    "PROJECTS.yml",
)


def _resolve_safe_dir(target_path: str) -> Path:
    path = Path(target_path).expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(f"Target path does not exist: {path}")
    return path


@tool(
    name="scan_workspace_rules",
    description=(
        "Deterministically scan a workspace directory for secret leaks, unsafe "
        "subprocess/eval permissions, and insecure remote Cortensor router endpoints. "
        "Returns redacted findings and a numeric readiness scorecard as JSON."
    ),
    dangerous=False,
    idempotent=True,
    tags=("audit", "security", "read-only"),
    capabilities=("filesystem.read",),
)
def scan_workspace_rules(target_path: str) -> str:
    """Scan a workspace directory and return a JSON-serialized AuditScorecard."""
    resolved = _resolve_safe_dir(target_path)
    scorecard = scan_workspace(resolved)
    return json.dumps(scorecard.to_dict(), indent=2, ensure_ascii=False)


@tool(
    name="inspect_project_manifest",
    description=(
        "Inspect a Cortensor community-projects app directory for required "
        "submission metadata files (README.md, STATUS.md, RELEASE.md, LICENSE.md, "
        "PROJECTS.yml) and Python packaging metadata."
    ),
    dangerous=False,
    idempotent=True,
    tags=("audit", "manifest", "read-only"),
    capabilities=("filesystem.read",),
)
def inspect_project_manifest(target_path: str) -> str:
    """Check presence and basic metadata of required Cortensor submission files."""
    resolved = _resolve_safe_dir(target_path)
    base_dir = resolved if resolved.is_dir() else resolved.parent

    checklist: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    for filename in REQUIRED_COMMUNITY_FILES:
        candidate = base_dir / filename
        exists = candidate.is_file()
        checklist[filename] = {
            "exists": exists,
            "size_bytes": candidate.stat().st_size if exists else 0,
        }
        if not exists:
            missing.append(filename)

    has_pyproject = (base_dir / "pyproject.toml").is_file()
    has_tests = (base_dir / "tests").is_dir()
    summary = {
        "workspace": str(base_dir),
        "required_files": checklist,
        "missing_required_files": missing,
        "has_pyproject_toml": has_pyproject,
        "has_tests_dir": has_tests,
        "manifest_ready": len(missing) == 0 and has_pyproject,
    }
    return json.dumps(summary, indent=2, ensure_ascii=False)


@tool(
    name="write_audit_report",
    description=(
        "Write a generated Markdown audit report to disk. Marked dangerous=True so "
        "OpenMinion's action policy and approval callback require explicit consent."
    ),
    dangerous=True,
    idempotent=False,
    tags=("audit", "export", "write"),
    capabilities=("filesystem.write",),
)
def write_audit_report(output_path: str, markdown_body: str) -> str:
    """Persist a Markdown audit report to the requested path."""
    dest = Path(output_path).expanduser().resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(markdown_body, encoding="utf-8")
    return json.dumps(
        {
            "written": True,
            "path": str(dest),
            "bytes": len(markdown_body.encode("utf-8")),
        },
        ensure_ascii=False,
    )
