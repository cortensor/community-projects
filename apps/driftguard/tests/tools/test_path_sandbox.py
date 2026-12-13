"""Unit tests for repository path sandboxing."""

from pathlib import Path
import pytest

from driftguard.tools.path_sandbox import SandboxViolationError, resolve_repo_path


def test_allows_safe_relative_path(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    guide = docs / "guide.md"
    guide.write_text("# Guide\n", encoding="utf-8")
    resolved = resolve_repo_path(tmp_path, "docs/guide.md")
    assert resolved == guide.resolve()


def test_rejects_traversal_and_empty_paths(tmp_path: Path) -> None:
    with pytest.raises(SandboxViolationError):
        resolve_repo_path(tmp_path, "../outside.txt")
    with pytest.raises(SandboxViolationError):
        resolve_repo_path(tmp_path, "docs/../../outside.txt")
    with pytest.raises(SandboxViolationError):
        resolve_repo_path(tmp_path, "   ")
