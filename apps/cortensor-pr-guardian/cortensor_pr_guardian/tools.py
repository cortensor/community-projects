"""OpenMinion @tool definitions for auditing Cortensor & OpenMinion PR readiness."""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from openminion import tool

REQUIRED_HACKATHON_FILES = (
    "README.md",
    "STATUS.md",
    "RELEASE.md",
    "BUILDING_BLOCKS_TESTED.md",
    "WHAT_WE_LEARNED.md",
    ".gitignore",
)

IGNORED_DIRS = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    "node_modules",
    ".openminion",
}

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("OpenAI / OpenRouter / Generic sk- key", re.compile(r"\bsk-(?:or-v1-|proj-)?[A-Za-z0-9_-]{20,}\b")),
    ("Groq API key", re.compile(r"\bgsk_[A-Za-z0-9]{20,}\b")),
    ("Google / Gemini API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("CoinGecko Pro API key", re.compile(r"\bCG-[A-Za-z0-9]{20,}\b")),
    ("GitHub Personal Access Token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b")),
    ("Private Key PEM Block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
]

FORBIDDEN_ARTIFACTS = {".env", ".env.local", ".env.production", "openminion.db"}


def _resolve_target_dir(repo_path: str) -> Path:
    path = Path(repo_path).expanduser().resolve()
    if not path.exists() or not path.is_dir():
        raise ValueError(f"Target directory does not exist: {repo_path}")
    return path


def _iter_project_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for item in root.rglob("*"):
        if any(part in IGNORED_DIRS for part in item.relative_to(root).parts):
            continue
        if item.is_file():
            files.append(item)
    return files


@tool(
    name="scan_repo_structure",
    description=(
        "Inspect a Cortensor/OpenMinion project folder for required Hackathon #5 "
        "and community-projects files (README, STATUS, RELEASE, BUILDING_BLOCKS_TESTED, "
        "WHAT_WE_LEARNED, tests/, .gitignore, MIT license)."
    ),
    min_scope="READ_ONLY",
    idempotent=True,
    tags=("audit", "structure", "cortensor"),
)
def scan_repo_structure(repo_path: str) -> str:
    """Return a JSON report of required documentation and project structure checks."""
    root = _resolve_target_dir(repo_path)
    present: list[str] = []
    missing: list[str] = []

    for rel in REQUIRED_HACKATHON_FILES:
        if (root / rel).is_file():
            present.append(rel)
        else:
            missing.append(rel)

    has_tests_dir = (root / "tests").is_dir() and any((root / "tests").glob("test_*.py"))
    has_license = (root / "LICENSE").is_file() or (root / "LICENSE.md").is_file()
    if not has_license and (root / "README.md").is_file():
        readme_text = (root / "README.md").read_text(encoding="utf-8", errors="ignore")
        has_license = "MIT" in readme_text

    total_checks = len(REQUIRED_HACKATHON_FILES) + 2
    passed_checks = len(present) + int(has_tests_dir) + int(has_license)

    result: dict[str, Any] = {
        "repo_path": str(root),
        "score": f"{passed_checks}/{total_checks}",
        "present_files": present,
        "missing_files": missing,
        "has_tests_dir": has_tests_dir,
        "has_mit_license_notice": has_license,
        "ready": len(missing) == 0 and has_tests_dir and has_license,
    }
    return json.dumps(result, indent=2)


@tool(
    name="audit_secrets_and_hygiene",
    description=(
        "Scan a project directory for accidentally committed .env files, hardcoded API keys, "
        "SQLite state DBs, or private keys before opening a public PR."
    ),
    min_scope="READ_ONLY",
    idempotent=True,
    tags=("audit", "security", "hygiene"),
)
def audit_secrets_and_hygiene(repo_path: str) -> str:
    """Scan text files for secret patterns and forbidden local artifacts."""
    root = _resolve_target_dir(repo_path)
    findings: list[dict[str, Any]] = []
    scanned_files = 0

    for item in _iter_project_files(root):
        rel = str(item.relative_to(root)).replace("\\", "/")
        if item.name in FORBIDDEN_ARTIFACTS or item.suffix == ".db":
            findings.append({"file": rel, "type": "forbidden_artifact", "detail": item.name})
            continue

        if item.stat().st_size > 512_000:
            continue
        if item.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".mp4", ".zip", ".whl", ".pyc"}:
            continue

        scanned_files += 1
        try:
            text = item.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        # Ignore our own test fixture regex definitions if scanning self
        if rel.endswith("tools.py") and "SECRET_PATTERNS" in text:
            continue

        for label, pattern in SECRET_PATTERNS:
            for match in pattern.finditer(text):
                line_no = text.count("\n", 0, match.start()) + 1
                redacted = match.group(0)[:6] + "..." + match.group(0)[-3:]
                findings.append(
                    {
                        "file": rel,
                        "line": line_no,
                        "type": "potential_secret",
                        "label": label,
                        "snippet": redacted,
                    }
                )

    result = {
        "repo_path": str(root),
        "scanned_files": scanned_files,
        "finding_count": len(findings),
        "clean": len(findings) == 0,
        "findings": findings[:25],
    }
    return json.dumps(result, indent=2)


@tool(
    name="inspect_openminion_usage",
    description=(
        "Statically inspect Python files via AST to verify real OpenMinion 0.1.x SDK usage "
        "(Agent, APIRuntime, @tool, OpenMinionConfig, etc.) and dependency pinning."
    ),
    min_scope="READ_ONLY",
    idempotent=True,
    tags=("audit", "openminion", "sdk"),
)
def inspect_openminion_usage(repo_path: str) -> str:
    """Inspect Python AST imports and dependency files for OpenMinion SDK integration."""
    root = _resolve_target_dir(repo_path)
    imported_symbols: set[str] = set()
    files_using_sdk: list[str] = []

    for item in _iter_project_files(root):
        if item.suffix != ".py":
            continue
        try:
            tree = ast.parse(item.read_text(encoding="utf-8", errors="ignore"), filename=str(item))
        except SyntaxError:
            continue

        file_hit = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "openminion" or alias.name.startswith("openminion."):
                        imported_symbols.add(alias.name)
                        file_hit = True
            elif isinstance(node, ast.ImportFrom) and node.module:
                if node.module == "openminion" or node.module.startswith("openminion."):
                    for alias in node.names:
                        imported_symbols.add(f"{node.module}.{alias.name}")
                    file_hit = True
        if file_hit:
            files_using_sdk.append(str(item.relative_to(root)).replace("\\", "/"))

    pinned_in: list[str] = []
    for dep_file in ("pyproject.toml", "requirements.txt"):
        dep_path = root / dep_file
        if dep_path.is_file():
            content = dep_path.read_text(encoding="utf-8", errors="ignore")
            if "openminion" in content.lower():
                pinned_in.append(dep_file)

    meaningful = any(
        any(sym.endswith(f".{name}") for name in ("Agent", "APIRuntime", "tool", "OpenMinionConfig"))
        for sym in imported_symbols
    )
    result = {
        "repo_path": str(root),
        "meaningful_sdk_usage": meaningful,
        "files_using_openminion": sorted(files_using_sdk),
        "imported_symbols": sorted(imported_symbols),
        "dependency_declared_in": pinned_in,
    }
    return json.dumps(result, indent=2)


@tool(
    name="run_offline_test_suite",
    description=(
        "Run the target project's offline pytest suite with a bounded timeout to verify "
        "deterministic tests pass without external API keys."
    ),
    min_scope="READ_ONLY",
    idempotent=True,
    tags=("audit", "testing", "reproducibility"),
)
def run_offline_test_suite(repo_path: str) -> str:
    """Run pytest -q on target_dir/tests if present and return summarized output."""
    root = _resolve_target_dir(repo_path)
    tests_dir = root / "tests"
    if not tests_dir.is_dir():
        return json.dumps({"repo_path": str(root), "passed": False, "error": "No tests/ directory found"}, indent=2)

    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", str(tests_dir)],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=45,
            check=False,
        )
        summary_lines = [line for line in (proc.stdout + "\n" + proc.stderr).splitlines() if line.strip()]
        return json.dumps(
            {
                "repo_path": str(root),
                "returncode": proc.returncode,
                "passed": proc.returncode == 0,
                "tail": summary_lines[-8:],
            },
            indent=2,
        )
    except subprocess.TimeoutExpired:
        return json.dumps({"repo_path": str(root), "passed": False, "error": "pytest timed out after 45s"}, indent=2)


@tool(
    name="write_readiness_report",
    description=(
        "Write a Markdown PR readiness report (READINESS_REPORT.md) into the target project folder. "
        "Because this modifies disk, OpenMinion requires explicit operator approval."
    ),
    idempotent=True,
    tags=("report", "write", "cortensor"),
)
def write_readiness_report(repo_path: str, markdown_content: str, filename: str = "READINESS_REPORT.md") -> str:
    """Persist an audit report file inside the target directory (write-gated)."""
    root = _resolve_target_dir(repo_path)
    safe_name = Path(filename).name
    if not safe_name.endswith(".md"):
        raise ValueError("Report filename must end with .md")
    out_path = root / safe_name
    out_path.write_text(markdown_content.strip() + "\n", encoding="utf-8")
    return json.dumps(
        {
            "written": True,
            "path": str(out_path),
            "bytes": out_path.stat().st_size,
        },
        indent=2,
    )


ALL_TOOLS = [
    scan_repo_structure,
    audit_secrets_and_hygiene,
    inspect_openminion_usage,
    run_offline_test_suite,
    write_readiness_report,
]
