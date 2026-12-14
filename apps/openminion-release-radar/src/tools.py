"""Custom OpenMinion @tool definitions for Repository Health & Release Triage."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from openminion import tool

IGNORE_DIRS = {
    ".git",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    "bin",
    "obj",
    "dist",
    "build",
    ".run-logs",
    ".video-build",
    "catalog",
    "reports",
}

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("OpenAI-style key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("GitHub PAT", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("AWS Access Key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Private Key PEM", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
]

TEXT_EXTENSIONS = {
    ".py",
    ".js",
    ".ts",
    ".mjs",
    ".cjs",
    ".cs",
    ".json",
    ".md",
    ".yml",
    ".yaml",
    ".toml",
    ".html",
    ".css",
    ".sh",
    ".ps1",
}


def _iter_repo_files(root: Path, max_files: int = 400) -> list[Path]:
    files: list[Path] = []
    for current, dirs, filenames in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in IGNORE_DIRS and not d.startswith(".pytest"))
        for fname in sorted(filenames):
            files.append(Path(current) / fname)
            if len(files) >= max_files:
                return files
    return files


@tool(idempotent=True, tags=("repo", "layout"))
def scan_repository_layout(root_dir: str) -> dict[str, Any]:
    """Scan a project directory for language breakdown, docs, tests, and CI files.

    Args:
        root_dir: Absolute or relative path to the repository root to inspect.
    """
    root = Path(root_dir).resolve()
    if not root.exists() or not root.is_dir():
        return {"error": f"Directory does not exist: {root}"}

    files = _iter_repo_files(root)
    by_ext: dict[str, int] = {}
    top_entries = sorted(p.name for p in root.iterdir() if p.name not in IGNORE_DIRS)
    has_readme = False
    has_license = False
    test_files: list[str] = []
    ci_files: list[str] = []

    for f in files:
        rel = f.relative_to(root).as_posix()
        ext = f.suffix.lower() or "(no-ext)"
        by_ext[ext] = by_ext.get(ext, 0) + 1
        low = f.name.lower()
        if low.startswith("readme"):
            has_readme = True
        if low.startswith("license"):
            has_license = True
        if "test" in rel.lower() and ext in {".py", ".js", ".ts", ".cs", ".mjs"}:
            test_files.append(rel)
        if rel.startswith(".github/workflows/"):
            ci_files.append(rel)

    top_langs = sorted(by_ext.items(), key=lambda kv: (-kv[1], kv[0]))[:8]
    return {
        "root": str(root),
        "total_files_scanned": len(files),
        "top_level_entries": top_entries[:25],
        "extension_counts": dict(top_langs),
        "has_readme": has_readme,
        "has_license": has_license,
        "test_file_count": len(test_files),
        "test_files": test_files[:15],
        "ci_workflows": ci_files,
    }


@tool(idempotent=True, tags=("repo", "security", "hygiene"))
def scan_code_risks(root_dir: str) -> dict[str, Any]:
    """Scan source files for hardcoded secret patterns, TODO/FIXME markers, and oversized files.

    Args:
        root_dir: Path to the repository root to audit.
    """
    root = Path(root_dir).resolve()
    if not root.exists() or not root.is_dir():
        return {"error": f"Directory does not exist: {root}"}

    files = _iter_repo_files(root)
    secret_hits: list[dict[str, Any]] = []
    todo_hits: list[dict[str, Any]] = []
    large_files: list[dict[str, Any]] = []

    for f in files:
        if f.suffix.lower() not in TEXT_EXTENSIONS:
            continue
        rel = f.relative_to(root).as_posix()
        try:
            text = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        lines = text.splitlines()
        if len(lines) > 800:
            large_files.append({"file": rel, "lines": len(lines)})

        for idx, line in enumerate(lines, start=1):
            for label, pat in SECRET_PATTERNS:
                if pat.search(line):
                    secret_hits.append({"file": rel, "line": idx, "kind": label})
            if ("TODO" in line or "FIXME" in line) and len(todo_hits) < 25:
                todo_hits.append({"file": rel, "line": idx, "snippet": line.strip()[:120]})

    return {
        "secret_pattern_hits": secret_hits,
        "todo_fixme_count": len(todo_hits),
        "todo_samples": todo_hits[:10],
        "large_files_over_800_lines": large_files[:10],
    }


@tool(idempotent=True, tags=("repo", "manifests"))
def inspect_manifests(root_dir: str) -> dict[str, Any]:
    """Inspect package.json, pyproject.toml, or requirements.txt for dependencies and test scripts.

    Args:
        root_dir: Path to the repository root.
    """
    root = Path(root_dir).resolve()
    if not root.exists() or not root.is_dir():
        return {"error": f"Directory does not exist: {root}"}

    summary: dict[str, Any] = {"manifests_found": []}

    pkg_json = root / "package.json"
    if pkg_json.is_file():
        summary["manifests_found"].append("package.json")
        try:
            data = json.loads(pkg_json.read_text(encoding="utf-8-sig"))
            summary["node"] = {
                "name": data.get("name"),
                "version": data.get("version"),
                "license": data.get("license"),
                "scripts": data.get("scripts", {}),
                "dependency_count": len(data.get("dependencies", {})),
                "dev_dependency_count": len(data.get("devDependencies", {})),
            }
        except (OSError, json.JSONDecodeError) as exc:
            summary["node_error"] = str(exc)

    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        summary["manifests_found"].append("pyproject.toml")
        summary["pyproject_preview"] = pyproject.read_text(encoding="utf-8", errors="ignore")[:800]

    req = root / "requirements.txt"
    if req.is_file():
        summary["manifests_found"].append("requirements.txt")
        reqs = [ln.strip() for ln in req.read_text(encoding="utf-8", errors="ignore").splitlines() if ln.strip() and not ln.strip().startswith("#")]
        summary["requirements"] = reqs[:25]

    return summary
