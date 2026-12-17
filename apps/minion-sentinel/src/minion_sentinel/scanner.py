"""Deterministic repository inspection, secret scan, and OpenMinion compliance checks."""

from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any


_SKIP_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".openminion",
    "node_modules",
    "dist",
    "build",
}

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("OpenAI-style key", re.compile(r"\bsk-[A-Za-z0-9]{16,}\b")),
    ("GitHub PAT", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("AWS Access Key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    (
        "Private Key Header",
        re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    ),
    (
        "Hardcoded API Secret",
        re.compile(
            r"""(?i)\b(?:CORTENSOR_API_KEY|OPENAI_API_KEY|GEMINI_API_KEY|ANTHROPIC_API_KEY|API_SECRET)\s*=\s*['"][A-Za-z0-9_\-]{12,}['"]"""
        ),
    ),
)

_APPROVED_OPENMINION_ROOTS = ("openminion", "openminion.api", "openminion.tools")


def resolve_repo_root(repo_path: str | Path) -> Path:
    """Resolve an existing directory as the bounded audit root."""
    root = Path(repo_path).expanduser().resolve()
    if not root.exists() or not root.is_dir():
        raise ValueError(f"Target repository path is not an existing directory: {repo_path}")
    return root


def _iter_repo_files(root: Path, *, max_files: int = 400) -> list[Path]:
    files: list[Path] = []
    for current, dirs, filenames in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS and not d.endswith(".egg-info"))
        for fname in sorted(filenames):
            files.append(Path(current) / fname)
            if len(files) >= max_files:
                return files
    return files


def list_repo_files(repo_path: str | Path) -> dict[str, Any]:
    """Summarize files and key Hackathon #5 submission artifacts in the target repo."""
    root = resolve_repo_root(repo_path)
    files = _iter_repo_files(root)
    rel_paths = [p.relative_to(root).as_posix() for p in files]
    lower_set = {p.lower(): p for p in rel_paths}
    return {
        "repo_name": root.name,
        "repo_root": str(root),
        "file_count": len(rel_paths),
        "files": rel_paths[:120],
        "truncated": len(rel_paths) > 120,
        "has_readme": "readme.md" in lower_set,
        "has_pyproject": "pyproject.toml" in lower_set,
        "has_tests": any(p.startswith("tests/") or "/tests/" in p for p in lower_set),
        "has_skills": any(".agents/skills/" in p for p in lower_set),
        "has_building_blocks_note": any("building_blocks" in p for p in lower_set),
        "has_what_we_learned_note": any("what_we_learned" in p for p in lower_set),
    }


def read_git_diff(repo_path: str | Path, base_ref: str = "HEAD") -> dict[str, Any]:
    """Read git status and diff against base_ref (bounded for LLM context)."""
    root = resolve_repo_root(repo_path)
    if not (root / ".git").exists():
        return {
            "is_git_repo": False,
            "status": "",
            "diff": "",
            "note": "Target directory is not a standalone git checkout.",
        }
    status_proc = subprocess.run(
        ["git", "-C", str(root), "status", "--short"],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    diff_proc = subprocess.run(
        ["git", "-C", str(root), "diff", base_ref],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )
    diff_text = diff_proc.stdout
    if diff_proc.returncode != 0:
        diff_proc = subprocess.run(
            ["git", "-C", str(root), "diff"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        diff_text = diff_proc.stdout
    return {
        "is_git_repo": True,
        "base_ref": base_ref,
        "status": status_proc.stdout.strip()[:4000],
        "diff": diff_text[:8000],
        "diff_truncated": len(diff_text) > 8000,
    }


def _redact(match_text: str) -> str:
    if len(match_text) <= 8:
        return "***"
    return f"{match_text[:4]}...{match_text[-3:]}"


def scan_repo_secrets(repo_path: str | Path) -> dict[str, Any]:
    """Scan text files in repo_path for accidental secret literals (redacted)."""
    root = resolve_repo_root(repo_path)
    findings: list[dict[str, Any]] = []
    scanned_files = 0
    for path in _iter_repo_files(root):
        if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".ico", ".db", ".sqlite", ".whl", ".zip"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        scanned_files += 1
        rel = path.relative_to(root).as_posix()
        for line_no, line in enumerate(text.splitlines(), start=1):
            for label, pattern in _SECRET_PATTERNS:
                match = pattern.search(line)
                if match:
                    findings.append(
                        {
                            "file_path": rel,
                            "line": line_no,
                            "pattern": label,
                            "redacted_match": _redact(match.group(0)),
                        }
                    )
    return {
        "scanned_files": scanned_files,
        "secret_hits": len(findings),
        "findings": findings,
    }


def check_openminion_sdk_usage(repo_path: str | Path) -> dict[str, Any]:
    """Audit Python files for OpenMinion 0.1 public API usage vs internal imports."""
    root = resolve_repo_root(repo_path)
    public_imports: list[dict[str, Any]] = []
    internal_imports: list[dict[str, Any]] = []
    python_files = 0

    for path in _iter_repo_files(root):
        if path.suffix != ".py":
            continue
        python_files += 1
        rel = path.relative_to(root).as_posix()
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        except (OSError, SyntaxError) as exc:
            internal_imports.append(
                {
                    "file_path": rel,
                    "line": getattr(exc, "lineno", 1) or 1,
                    "module": "<syntax-error>",
                    "reason": str(exc),
                }
            )
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "openminion" or alias.name.startswith("openminion."):
                        _classify_import(
                            rel, node.lineno, alias.name, public_imports, internal_imports
                        )
            elif isinstance(node, ast.ImportFrom) and node.module:
                if node.module == "openminion" or node.module.startswith("openminion."):
                    _classify_import(
                        rel, node.lineno, node.module, public_imports, internal_imports
                    )

    readme_notes = _check_readme_basics(root)
    return {
        "python_files_scanned": python_files,
        "uses_openminion_sdk": bool(public_imports or internal_imports),
        "public_imports": public_imports,
        "internal_or_unsupported_imports": internal_imports,
        "readme_checks": readme_notes,
    }


def _classify_import(
    rel_path: str,
    line: int,
    module_name: str,
    public_imports: list[dict[str, Any]],
    internal_imports: list[dict[str, Any]],
) -> None:
    if module_name in _APPROVED_OPENMINION_ROOTS:
        public_imports.append({"file_path": rel_path, "line": line, "module": module_name})
        return
    internal_imports.append(
        {
            "file_path": rel_path,
            "line": line,
            "module": module_name,
            "reason": "Imports internal OpenMinion module outside documented 0.1 public roots "
            "(openminion, openminion.api, openminion.tools).",
        }
    )


def _check_readme_basics(root: Path) -> dict[str, Any]:
    readme = next((p for p in root.iterdir() if p.is_file() and p.name.lower() == "readme.md"), None)
    if readme is None:
        return {"present": False, "has_setup_steps": False, "has_run_steps": False}
    text = readme.read_text(encoding="utf-8", errors="replace").lower()
    return {
        "present": True,
        "has_setup_steps": any(tok in text for tok in ("pip install", "setup", "uv ", "venv")),
        "has_run_steps": any(tok in text for tok in ("python ", "openminion ", "pytest", "usage")),
    }


def run_pytest_smoke(repo_path: str | Path) -> dict[str, Any]:
    """Run pytest inside repo_path using the active Python interpreter."""
    root = resolve_repo_root(repo_path)
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q"],
        cwd=str(root),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    return {
        "exit_code": proc.returncode,
        "passed": proc.returncode == 0,
        "stdout": proc.stdout[-4000:],
        "stderr": proc.stderr[-2000:],
    }


def write_release_audit_file(
    repo_path: str | Path,
    content: str,
    filename: str = "RELEASE_AUDIT.md",
) -> dict[str, Any]:
    """Write a release audit artifact strictly inside repo_path."""
    root = resolve_repo_root(repo_path)
    clean_name = Path(filename).name
    if not clean_name or clean_name in {".", ".."} or clean_name != filename.strip():
        raise ValueError("filename must be a simple file name inside the repository root")
    target = (root / clean_name).resolve()
    if target.parent != root:
        raise ValueError("Refusing to write outside target repository root")
    target.write_text(content, encoding="utf-8")
    return {
        "written": True,
        "path": str(target),
        "bytes": target.stat().st_size,
    }
