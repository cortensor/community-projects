"""Read-only OpenMinion @tool for scanning Markdown files into Claims."""

from __future__ import annotations

import json
from pathlib import Path

from openminion import tool

from driftguard.domain.markdown_claim_parser import extract_claims_from_markdown
from driftguard.tools.path_sandbox import SandboxViolationError, resolve_repo_path


def _iter_markdown_files(base_path: Path) -> list[Path]:
    if base_path.is_file():
        return [base_path] if base_path.suffix.lower() == ".md" else []
    if not base_path.is_dir():
        return []
    return sorted(p for p in base_path.rglob("*.md") if ".venv" not in p.parts)


@tool(min_scope="READ_ONLY", idempotent=True)
def scan_markdown_claims(repo_path: str, docs_rel_path: str, cli_binaries_csv: str) -> str:
    """Extract deterministic CLI, import, and path claims from Markdown docs."""
    root = Path(repo_path).resolve()
    try:
        docs_target = root if docs_rel_path.strip() in {"", "."} else resolve_repo_path(root, docs_rel_path)
    except SandboxViolationError as exc:
        return json.dumps({"error": str(exc), "total": 0, "claims": []})

    binaries = [b.strip() for b in cli_binaries_csv.split(",") if b.strip()]
    collected = []
    for md_file in _iter_markdown_files(docs_target):
        rel_str = md_file.resolve().relative_to(root).as_posix()
        text = md_file.read_text(encoding="utf-8", errors="replace")
        for claim in extract_claims_from_markdown(text, rel_str, cli_binaries=binaries):
            collected.append(claim.model_dump(mode="json"))

    return json.dumps({"total": len(collected), "claims": collected}, indent=2)
