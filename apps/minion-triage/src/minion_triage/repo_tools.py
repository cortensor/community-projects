"""Repository verification helpers and OpenMinion @tool factories."""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import re
from typing import Any, Callable

from openminion import tool


_IGNORED_DIRS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".openminion",
    "dist",
    "build",
}


def _portable_display_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return str(path)


def resolve_confined_path(root: Path, relative_path: str) -> Path:
    """Resolve ``relative_path`` strictly inside ``root``; reject path traversal."""
    root_resolved = root.resolve()
    cleaned = (relative_path or "").strip().replace("\\", "/")
    candidate = (root_resolved / cleaned).resolve()
    try:
        candidate.relative_to(root_resolved)
    except ValueError as exc:
        raise ValueError(
            f"Path {relative_path!r} escapes workspace root {root_resolved}"
        ) from exc
    return candidate


def list_repo_files(root: Path, subpath: str = "", limit: int = 80) -> list[str]:
    base = resolve_confined_path(root, subpath)
    root_resolved = root.resolve()
    if not base.exists():
        return []
    if base.is_file():
        return [base.relative_to(root_resolved).as_posix()]
    results: list[str] = []
    max_items = max(1, limit)
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in sorted(dirnames) if d not in _IGNORED_DIRS]
        for filename in sorted(filenames):
            item = Path(dirpath) / filename
            results.append(item.relative_to(root_resolved).as_posix())
            if len(results) >= max_items:
                return results
    return results


def verify_file_and_symbol(
    root: Path,
    relative_path: str,
    symbol: str = "",
) -> dict[str, Any]:
    """Verify whether a file exists in the target repo and locate any mentioned symbol."""
    try:
        target = resolve_confined_path(root, relative_path)
    except ValueError as exc:
        return {
            "path": relative_path,
            "exists": False,
            "line_count": 0,
            "matched_symbols": [],
            "status": "outside_workspace",
            "notes": str(exc),
        }

    if not target.is_file():
        return {
            "path": relative_path,
            "exists": False,
            "line_count": 0,
            "matched_symbols": [],
            "status": "stale_or_missing",
            "notes": f"Referenced file '{relative_path}' was not found in target repository.",
        }

    text = target.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    matched_symbols: list[str] = []
    search_tokens = [tok.strip() for tok in symbol.split(",") if tok.strip()]
    if not search_tokens:
        # Discover top-level function/class definitions for helpful grounding
        for idx, line in enumerate(lines, start=1):
            m = re.match(
                r"^\s*(?:async\s+def|def|class|export\s+(?:async\s+)?function|function)\s+([A-Za-z_][A-Za-z0-9_]*)",
                line,
            )
            if m:
                matched_symbols.append(f"{m.group(1)}@L{idx}")
    else:
        for tok in search_tokens:
            leaf = tok.split(".")[-1]
            for idx, line in enumerate(lines, start=1):
                if leaf in line:
                    matched_symbols.append(f"{tok}@L{idx}")
                    break

    notes = (
        f"Verified {relative_path} ({len(lines)} lines)"
        + (f"; matched symbols: {', '.join(matched_symbols)}" if matched_symbols else "")
    )
    return {
        "path": relative_path,
        "exists": True,
        "line_count": len(lines),
        "matched_symbols": matched_symbols,
        "status": "verified",
        "notes": notes,
    }


def read_bounded_excerpt(
    root: Path,
    relative_path: str,
    start_line: int = 1,
    end_line: int = 80,
) -> dict[str, Any]:
    """Read a bounded, line-numbered excerpt from a file inside ``root``."""
    try:
        target = resolve_confined_path(root, relative_path)
    except ValueError as exc:
        return {
            "ok": False,
            "path": relative_path,
            "error": str(exc),
            "excerpt": "",
        }
    if not target.is_file():
        return {
            "ok": False,
            "path": relative_path,
            "error": f"File not found: {relative_path}",
            "excerpt": "",
        }
    lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
    start = max(1, int(start_line))
    end = min(len(lines), max(start, int(end_line)))
    numbered = [f"{idx:4d} | {lines[idx - 1]}" for idx in range(start, end + 1)]
    return {
        "ok": True,
        "path": relative_path,
        "start_line": start,
        "end_line": end,
        "total_lines": len(lines),
        "excerpt": "\n".join(numbered),
    }


@dataclass
class RepoToolSuite:
    """Bound OpenMinion @tool functions plus an audit log of every tool call."""

    inspect_repo_tree: Callable[..., Any]
    verify_file_reference: Callable[..., Any]
    read_code_excerpt: Callable[..., Any]
    write_test_stub: Callable[..., Any]
    invocations: list[dict[str, Any]] = field(default_factory=list)
    written_files: list[str] = field(default_factory=list)


def build_repo_tools(repo_root: Path, output_root: Path) -> RepoToolSuite:
    """Create workspace-confined OpenMinion @tool callables.

    - ``inspect_repo_tree``, ``verify_file_reference``, and ``read_code_excerpt`` declare
      ``min_scope="READ_ONLY", idempotent=True`` so OpenMinion's ActionPolicy permits them
      without interrupting the workflow.
    - ``write_test_stub`` intentionally uses OpenMinion's default ``WRITE_SAFE`` scope
      (``idempotent=False``) so OpenMinion's ActionPolicy enforces explicit operator
      approval via ``approval_callback`` before any file is written to disk.
    """
    invocations: list[dict[str, Any]] = []
    written_files: list[str] = []
    resolved_repo = repo_root.resolve()
    resolved_output = output_root.resolve()

    @tool(
        name="inspect_repo_tree",
        min_scope="READ_ONLY",
        idempotent=True,
        tags=("triage", "repo"),
    )
    def inspect_repo_tree(subpath: str = "", limit: int = 60) -> dict[str, Any]:
        """List files inside the target repository workspace (read-only)."""
        try:
            files = list_repo_files(resolved_repo, subpath=subpath, limit=limit)
        except ValueError as exc:
            return {"ok": False, "repo_root": str(resolved_repo), "error": str(exc), "files": []}
        invocations.append(
            {
                "tool": "inspect_repo_tree",
                "scope": "READ_ONLY",
                "args": {"subpath": subpath, "limit": limit},
                "count": len(files),
            }
        )
        return {"ok": True, "repo_root": str(resolved_repo), "files": files}

    @tool(
        name="verify_file_reference",
        min_scope="READ_ONLY",
        idempotent=True,
        tags=("triage", "verification"),
    )
    def verify_file_reference(relative_path: str, symbol: str = "") -> dict[str, Any]:
        """Check whether a file and optional symbol referenced in an issue exist in the repo."""
        result = verify_file_and_symbol(
            resolved_repo, relative_path=relative_path, symbol=symbol
        )
        invocations.append(
            {
                "tool": "verify_file_reference",
                "scope": "READ_ONLY",
                "args": {"relative_path": relative_path, "symbol": symbol},
                "status": result["status"],
            }
        )
        return {"ok": True, "data": result}

    @tool(
        name="read_code_excerpt",
        min_scope="READ_ONLY",
        idempotent=True,
        tags=("triage", "code"),
    )
    def read_code_excerpt(
        relative_path: str,
        start_line: int = 1,
        end_line: int = 80,
    ) -> dict[str, Any]:
        """Read a bounded, line-numbered source excerpt from the target repository."""
        result = read_bounded_excerpt(
            resolved_repo,
            relative_path=relative_path,
            start_line=start_line,
            end_line=end_line,
        )
        invocations.append(
            {
                "tool": "read_code_excerpt",
                "scope": "READ_ONLY",
                "args": {
                    "relative_path": relative_path,
                    "start_line": start_line,
                    "end_line": end_line,
                },
                "ok": result.get("ok", False),
            }
        )
        return result

    @tool(
        name="write_test_stub",
        tags=("triage", "stub", "write"),
    )
    def write_test_stub(relative_path: str, code: str) -> dict[str, Any]:
        """Write the generated minimal pytest or vitest reproduction stub into the output directory."""
        resolved_output.mkdir(parents=True, exist_ok=True)
        safe_rel = relative_path.strip().lstrip("/\\")
        target = resolve_confined_path(resolved_output, safe_rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(code.rstrip() + "\n", encoding="utf-8")
        written_files.append(str(target))
        display_target = _portable_display_path(target)
        invocations.append(
            {
                "tool": "write_test_stub",
                "scope": "WRITE_SAFE",
                "args": {"relative_path": safe_rel, "bytes": len(code)},
                "written_to": display_target,
            }
        )
        return {
            "ok": True,
            "written_path": display_target,
            "bytes": len(code),
            "content": f"Wrote minimal reproduction test stub to {display_target}",
        }

    return RepoToolSuite(
        inspect_repo_tree=inspect_repo_tree,
        verify_file_reference=verify_file_reference,
        read_code_excerpt=read_code_excerpt,
        write_test_stub=write_test_stub,
        invocations=invocations,
        written_files=written_files,
    )
