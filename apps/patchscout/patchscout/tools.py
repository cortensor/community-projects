"""Deterministic read-only OpenMinion @tool functions for PR risk triage."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

from openminion import tool

# Bounded in-memory audit log of every tool call executed during a workflow run.
TOOL_TRACE_LOG: list[dict[str, Any]] = []

HAZARD_RULES: list[tuple[str, str, re.Pattern[str], str]] = [
    (
        "HIGH",
        "command-injection",
        re.compile(r"subprocess\.\w+\([^)]*shell\s*=\s*True"),
        "Avoid shell=True with dynamic arguments; pass an argument list instead.",
    ),
    (
        "HIGH",
        "dynamic-eval",
        re.compile(r"\b(?:eval|exec)\s*\("),
        "Remove eval()/exec(); replace with ast.literal_eval or an explicit parser.",
    ),
    (
        "HIGH",
        "tls-verification-disabled",
        re.compile(r"verify\s*=\s*False"),
        "Never disable TLS certificate verification in outbound HTTP calls.",
    ),
    (
        "HIGH",
        "hardcoded-credential",
        re.compile(r"""(?:API_KEY|SECRET_KEY|PRIVATE_KEY|TOKEN)\s*=\s*['"][A-Za-z0-9_\-]{12,}['"]"""),
        "Move credentials out of source files into environment variables or secret stores.",
    ),
    (
        "MEDIUM",
        "bare-except",
        re.compile(r"^\s*except\s*:\s*$", re.MULTILINE),
        "Catch explicit exception subclasses rather than swallowing BaseException.",
    ),
]

SOURCE_EXTENSIONS = {".py", ".ts", ".tsx", ".js", ".sol", ".go"}
IGNORED_DIRS = {".git", ".venv", "node_modules", "__pycache__", "dist", "out", ".openminion"}


def reset_tool_trace() -> None:
    TOOL_TRACE_LOG.clear()


def _record_call(tool_name: str, args: dict[str, Any], summary: str) -> None:
    TOOL_TRACE_LOG.append({"tool": tool_name, "args": args, "summary": summary})


def _iter_source_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if any(part in IGNORED_DIRS for part in path.parts):
            continue
        if path.suffix in SOURCE_EXTENSIONS:
            files.append(path)
    return files


@tool(
    name="inspect_git_diff",
    min_scope="READ_ONLY",
    idempotent=True,
    tags=("git", "triage"),
)
def inspect_git_diff(repo_path: str, base_ref: str = "HEAD~1") -> str:
    """Inspect changed files and a bounded diff excerpt in a local git repository."""

    root = Path(repo_path).expanduser().resolve()
    if not root.exists():
        msg = json.dumps({"error": f"Repository path not found: {root}"})
        _record_call("inspect_git_diff", {"repo_path": str(root), "base_ref": base_ref}, "path not found")
        return msg

    # Resolve diff range gracefully even on single-commit repos.
    has_base = (
        subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--verify", base_ref],
            capture_output=True,
            text=True,
        ).returncode
        == 0
    )
    diff_cmd = (
        ["git", "-C", str(root), "diff", "--stat", f"{base_ref}..HEAD"]
        if has_base
        else ["git", "-C", str(root), "show", "--stat", "--format=%s", "HEAD"]
    )
    patch_cmd = (
        ["git", "-C", str(root), "diff", "--unified=2", f"{base_ref}..HEAD"]
        if has_base
        else ["git", "-C", str(root), "show", "--unified=2", "--format=", "HEAD"]
    )

    stat_proc = subprocess.run(diff_cmd, capture_output=True, text=True)
    patch_proc = subprocess.run(patch_cmd, capture_output=True, text=True)

    excerpt = patch_proc.stdout[:4500]
    payload = {
        "repo": root.name,
        "base_ref": base_ref if has_base else "ROOT_COMMIT",
        "stat": stat_proc.stdout.strip(),
        "diff_excerpt": excerpt,
        "truncated": len(patch_proc.stdout) > len(excerpt),
    }
    _record_call(
        "inspect_git_diff",
        {"repo_path": root.name, "base_ref": payload["base_ref"]},
        f"{len(stat_proc.stdout.splitlines())} stat lines, {len(excerpt)} diff chars",
    )
    return json.dumps(payload, indent=2)


@tool(
    name="scan_hazard_patterns",
    min_scope="READ_ONLY",
    idempotent=True,
    tags=("security", "triage"),
)
def scan_hazard_patterns(repo_path: str) -> str:
    """Scan repository source files for high-risk security and reliability hazards."""

    root = Path(repo_path).expanduser().resolve()
    if not root.exists():
        msg = json.dumps({"error": f"Repository path not found: {root}", "findings": []})
        _record_call("scan_hazard_patterns", {"repo_path": str(root)}, "path not found")
        return msg

    findings: list[dict[str, Any]] = []
    scanned = 0
    for fpath in _iter_source_files(root):
        rel = str(fpath.relative_to(root))
        if rel.startswith("tests/") or "test_" in fpath.name or ".test." in fpath.name:
            continue
        scanned += 1
        text = fpath.read_text(encoding="utf-8", errors="ignore")
        for severity, category, pattern, rec in HAZARD_RULES:
            for match in pattern.finditer(text):
                line_no = text.count("\n", 0, match.start()) + 1
                line_text = text.splitlines()[line_no - 1].strip() if text.splitlines() else match.group(0)
                findings.append(
                    {
                        "severity": severity,
                        "category": category,
                        "file_path": f"{rel}:{line_no}",
                        "evidence": line_text[:140],
                        "recommendation": rec,
                    }
                )

    payload = {
        "repo": root.name,
        "files_scanned": scanned,
        "hazard_count": len(findings),
        "findings": findings,
    }
    _record_call(
        "scan_hazard_patterns",
        {"repo_path": root.name},
        f"scanned {scanned} files, found {len(findings)} hazards",
    )
    return json.dumps(payload, indent=2)


@tool(
    name="check_test_pairing",
    min_scope="READ_ONLY",
    idempotent=True,
    tags=("testing", "triage"),
)
def check_test_pairing(repo_path: str) -> str:
    """Check whether source modules in the repository have paired unit tests."""

    root = Path(repo_path).expanduser().resolve()
    if not root.exists():
        msg = json.dumps({"error": f"Repository path not found: {root}"})
        _record_call("check_test_pairing", {"repo_path": str(root)}, "path not found")
        return msg

    all_files = _iter_source_files(root)
    test_files = [
        str(p.relative_to(root))
        for p in all_files
        if "test" in p.name.lower() or "tests" in p.parts
    ]
    src_files = [
        str(p.relative_to(root))
        for p in all_files
        if p.name != "__init__.py" and str(p.relative_to(root)) not in test_files
    ]
    test_blob = " ".join(test_files).lower()
    unpaired = [s for s in src_files if Path(s).stem.lower() not in test_blob]

    payload = {
        "repo": root.name,
        "source_file_count": len(src_files),
        "test_file_count": len(test_files),
        "unpaired_source_files": unpaired,
    }
    _record_call(
        "check_test_pairing",
        {"repo_path": root.name},
        f"{len(src_files)} src / {len(test_files)} tests / {len(unpaired)} unpaired",
    )
    return json.dumps(payload, indent=2)
