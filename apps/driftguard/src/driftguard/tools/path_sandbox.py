"""Canonical path sandboxing to prevent directory traversal outside repo root."""

from __future__ import annotations

from pathlib import Path


class SandboxViolationError(ValueError):
    """Raised when a requested path escapes the repository root boundary."""


def resolve_repo_path(repo_root: str | Path, relative_path: str) -> Path:
    """Resolve relative_path strictly inside repo_root or raise SandboxViolationError."""
    root = Path(repo_root).resolve()
    cleaned = relative_path.strip().lstrip("/\\")
    if not cleaned:
        raise SandboxViolationError("Empty relative path is not allowed.")

    candidate = (root / cleaned).resolve()
    if not candidate.is_relative_to(root):
        raise SandboxViolationError(
            f"Path escapes repository root: {relative_path!r}"
        )
    return candidate
