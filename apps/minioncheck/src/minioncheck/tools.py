"""OpenMinion @tool definitions for auditing repository & hackathon readiness."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

from openminion import tool

IGNORED_DIRS = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", ".openminion", "node_modules", "dist", "build"}

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("OpenAI-style key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    ("Google AI key", re.compile(r"\bAIza[0-9A-Za-z\-_]{35}\b")),
    ("GitHub token", re.compile(r"\b(?:ghp|gho|ghu|ghs)_[A-Za-z0-9]{30,}\b")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
]

REQUIRED_README_SECTIONS = [
    "building blocks tested",
    "what we learned",
]


def _resolve_repo(repo_path: str) -> Path:
    path = Path(repo_path).expanduser().resolve()
    if not path.exists() or not path.is_dir():
        raise ValueError(f"Repository path does not exist or is not a directory: {repo_path}")
    return path


def _iter_source_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for item in root.rglob("*"):
        if any(part in IGNORED_DIRS for part in item.parts):
            continue
        if item.is_file():
            files.append(item)
    return sorted(files)


@tool(min_scope="READ_ONLY", idempotent=True)
def scan_repository_structure(repo_path: str) -> str:
    """Inspect repository layout, Python packaging files, tests, and OpenMinion usage."""
    root = _resolve_repo(repo_path)
    files = _iter_source_files(root)
    rel_paths = [str(f.relative_to(root)).replace("\\", "/") for f in files]

    py_files = [p for p in rel_paths if p.endswith(".py")]
    test_files = [p for p in py_files if p.startswith("tests/") or Path(p).name.startswith("test_")]

    openminion_refs: list[str] = []
    for file_path in files:
        if file_path.suffix == ".py":
            try:
                text = file_path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if "openminion" in text:
                openminion_refs.append(str(file_path.relative_to(root)).replace("\\", "/"))

    payload = {
        "repo_name": root.name,
        "total_files": len(rel_paths),
        "python_files": len(py_files),
        "test_files": test_files,
        "has_readme": any(p.lower() == "readme.md" for p in rel_paths),
        "has_pyproject": "pyproject.toml" in rel_paths,
        "has_gitignore": ".gitignore" in rel_paths,
        "openminion_sdk_files": openminion_refs,
        "sample_files": rel_paths[:25],
    }
    return json.dumps(payload, indent=2)


@tool(min_scope="READ_ONLY", idempotent=True)
def check_secret_hygiene(repo_path: str) -> str:
    """Scan repository files for committed .env files or hardcoded API keys/tokens."""
    root = _resolve_repo(repo_path)
    files = _iter_source_files(root)

    tracked_env_files: list[str] = []
    secret_hits: list[dict[str, object]] = []

    for file_path in files:
        rel = str(file_path.relative_to(root)).replace("\\", "/")
        if file_path.name == ".env" or (file_path.name.startswith(".env.") and file_path.name != ".env.example"):
            tracked_env_files.append(rel)

        if file_path.stat().st_size > 512_000:
            continue
        try:
            content = file_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        for line_no, line in enumerate(content.splitlines(), start=1):
            for label, pattern in SECRET_PATTERNS:
                if pattern.search(line):
                    secret_hits.append({"file": rel, "line": line_no, "type": label})

    payload = {
        "clean": not tracked_env_files and not secret_hits,
        "env_files_present": tracked_env_files,
        "secret_pattern_hits": secret_hits,
    }
    return json.dumps(payload, indent=2)


@tool(min_scope="READ_ONLY", idempotent=True)
def check_submission_checklist(repo_path: str) -> str:
    """Verify Cortensor Hackathon #5 README sections and setup documentation."""
    root = _resolve_repo(repo_path)
    readme_path = root / "README.md"
    if not readme_path.exists():
        return json.dumps({"has_readme": False, "missing_sections": REQUIRED_README_SECTIONS, "has_setup_steps": False}, indent=2)

    text = readme_path.read_text(encoding="utf-8", errors="ignore")
    lower = text.lower()
    missing = [sec for sec in REQUIRED_README_SECTIONS if sec not in lower]
    has_setup = any(token in lower for token in ("install", "setup", "quick start", "pip install"))
    has_demo_note = "demo" in lower or "video" in lower

    payload = {
        "has_readme": True,
        "readme_length_chars": len(text),
        "missing_sections": missing,
        "has_setup_steps": has_setup,
        "mentions_demo_or_video": has_demo_note,
    }
    return json.dumps(payload, indent=2)


@tool(min_scope="READ_ONLY", idempotent=True)
def run_pytest_suite(repo_path: str) -> str:
    """Run pytest inside the target repository and return a concise pass/fail summary."""
    root = _resolve_repo(repo_path)
    if not (root / "tests").exists():
        return json.dumps({"ran": False, "reason": "No tests/ directory found."}, indent=2)

    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q"],
        cwd=str(root),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    output = (proc.stdout + "\n" + proc.stderr).strip()
    lines = output.splitlines()
    tail = "\n".join(lines[-15:]) if len(lines) > 15 else output

    return json.dumps(
        {
            "ran": True,
            "exit_code": proc.returncode,
            "passed": proc.returncode == 0,
            "summary": tail,
        },
        indent=2,
    )
