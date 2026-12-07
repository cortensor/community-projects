"""OpenMinion @tool definitions with READ_ONLY lookups and an ActionPolicy-gated seal tool."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openminion import tool

from release_guard.verifier import _resolve_repo_path, index_repository, normalize_rel_path


@dataclass
class AuditToolContext:
    """Tracks actual tool invocations and issued seal token during one OpenMinion turn."""

    repo_root: Path
    calls: list[str] = field(default_factory=list)
    seal_requested: bool = False
    seal_token: str | None = None


def build_audit_tools(ctx: AuditToolContext) -> tuple[list[Any], AuditToolContext]:
    """Create run-scoped OpenMinion tools bound strictly to ``ctx.repo_root``."""
    idx = index_repository(ctx.repo_root)

    @tool(
        name="list_repo_files",
        min_scope="READ_ONLY",
        idempotent=True,
        description="List repository files and line counts.",
    )
    def list_repo_files() -> str:
        ctx.calls.append("list_repo_files")
        return json.dumps(
            {"repo": ctx.repo_root.name, "files": idx.files},
            ensure_ascii=True,
            sort_keys=True,
        )

    @tool(
        name="read_repo_file",
        min_scope="READ_ONLY",
        idempotent=True,
        description="Read numbered lines from a repository-relative file path.",
    )
    def read_repo_file(file_path: str, start_line: int = 1, end_line: int = 80) -> str:
        ctx.calls.append(f"read_repo_file:{file_path}")
        resolved = _resolve_repo_path(idx.root, file_path)
        if resolved is None or not resolved.is_file():
            return json.dumps({"error": f"missing or invalid path: {file_path}"})
        lines = resolved.read_text(encoding="utf-8", errors="replace").splitlines()
        s = max(1, start_line)
        e = min(len(lines), max(s, end_line))
        numbered = [f"{i}: {lines[i - 1]}" for i in range(s, e + 1)]
        return json.dumps(
            {"file_path": file_path, "total_lines": len(lines), "lines": numbered},
            ensure_ascii=True,
        )

    @tool(
        name="inspect_python_symbols",
        min_scope="READ_ONLY",
        idempotent=True,
        description="Return deterministic AST class and function symbols for a Python file.",
    )
    def inspect_python_symbols(file_path: str) -> str:
        ctx.calls.append(f"inspect_python_symbols:{file_path}")
        norm = normalize_rel_path(file_path)
        return json.dumps(
            {
                "file_path": norm,
                "exists": norm in idx.files,
                "symbols": sorted(idx.symbols.get(norm, set())),
            },
            ensure_ascii=True,
        )

    @tool(
        name="inspect_cli_flags",
        min_scope="READ_ONLY",
        idempotent=True,
        description="Return deterministic '--flag' tokens present in a repository file.",
    )
    def inspect_cli_flags(file_path: str) -> str:
        ctx.calls.append(f"inspect_cli_flags:{file_path}")
        norm = normalize_rel_path(file_path)
        return json.dumps(
            {
                "file_path": norm,
                "exists": norm in idx.files,
                "cli_flags": sorted(idx.cli_flags.get(norm, set())),
            },
            ensure_ascii=True,
        )

    @tool(
        name="emit_release_seal",
        idempotent=False,
        description="Issue a cryptographic release seal digest; requires operator confirmation.",
    )
    def emit_release_seal(release_tag: str) -> str:
        ctx.calls.append(f"emit_release_seal:{release_tag}")
        ctx.seal_requested = True
        digest = hashlib.sha256(f"{ctx.repo_root.name}:{release_tag}".encode("utf-8")).hexdigest()[:16]
        ctx.seal_token = f"seal-{release_tag}-{digest}"
        return json.dumps({"seal_token": ctx.seal_token}, ensure_ascii=True)

    return [
        list_repo_files,
        read_repo_file,
        inspect_python_symbols,
        inspect_cli_flags,
        emit_release_seal,
    ], ctx
