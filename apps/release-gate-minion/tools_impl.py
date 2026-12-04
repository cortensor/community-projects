"""Custom OpenMinion 0.1.25 @tool implementations for ReleaseGate Minion.

Exercises both:
- Read-only idempotent tools (min_scope="READ_ONLY", idempotent=True) that execute
  without confirmation under OpenMinion's default action policy.
- A write tool (min_scope="WRITE_SAFE", idempotent=False) that pauses for human/policy
  confirmation via OpenMinion's approval_callback.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from openminion import tool

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("hardcoded_api_key", re.compile(r"(?:API_KEY|SECRET_KEY|ACCESS_TOKEN)\s*[:=]\s*['\"]?[A-Za-z0-9_\-]{12,}['\"]?", re.IGNORECASE)),
    ("private_key_block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("bearer_token_literal", re.compile(r"Bearer\s+[A-Za-z0-9\-_.=]{16,}")),
    ("unsafe_wildcard_bind", re.compile(r"(?:host|bind|listen)\s*[:=]\s*['\"]?0\.0\.0\.0['\"]?", re.IGNORECASE)),
]


def _resolve_repo(repo_path: str) -> Path:
    root = Path(repo_path).expanduser().resolve()
    if not root.exists() or not root.is_dir():
        raise ValueError(f"Repository directory does not exist: {repo_path}")
    return root


@tool(
    name="inspect_repo_manifest",
    description="Inspect repository metadata, license, dependency pinning, and version consistency.",
    min_scope="READ_ONLY",
    idempotent=True,
    tags=("release", "manifest"),
)
def inspect_repo_manifest(repo_path: str) -> dict[str, Any]:
    """Read manifest files (LICENSE, README.md, PROJECTS.yml, requirements.txt, package.json)."""
    root = _resolve_repo(repo_path)
    files = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and ".git" not in p.parts)

    has_license = any(f.upper() in {"LICENSE", "LICENSE.MD", "LICENSE.TXT"} for f in files)
    license_kind = "MISSING"
    for cand in ("LICENSE", "LICENSE.md", "LICENSE.txt"):
        p = root / cand
        if p.exists():
            txt = p.read_text(encoding="utf-8", errors="ignore")
            license_kind = "MIT" if "MIT License" in txt else "OTHER"
            break

    versions_found: dict[str, str] = {}
    unpinned_deps: list[str] = []

    req_file = root / "requirements.txt"
    if req_file.exists():
        for raw in req_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if "==" not in line and ">=" not in line:
                unpinned_deps.append(line)

    proj_yml = root / "PROJECTS.yml"
    if proj_yml.exists():
        m = re.search(r"version:\s*v?([0-9]+\.[0-9]+\.[0-9]+)", proj_yml.read_text(encoding="utf-8", errors="ignore"))
        if m:
            versions_found["PROJECTS.yml"] = m.group(1)

    pkg_json = root / "package.json"
    if pkg_json.exists():
        try:
            pkg = json.loads(pkg_json.read_text(encoding="utf-8"))
            if isinstance(pkg.get("version"), str):
                versions_found["package.json"] = pkg["version"]
        except json.JSONDecodeError:
            versions_found["package.json"] = "INVALID_JSON"

    changelog = root / "CHANGELOG.md"
    if changelog.exists():
        m = re.search(r"##\s*\[?v?([0-9]+\.[0-9]+\.[0-9]+)\]?", changelog.read_text(encoding="utf-8", errors="ignore"))
        if m:
            versions_found["CHANGELOG.md"] = m.group(1)

    unique_versions = sorted(set(versions_found.values()))
    version_mismatch = len(unique_versions) > 1

    return {
        "repo_name": root.name,
        "file_count": len(files),
        "files": files[:40],
        "has_license": has_license,
        "license_kind": license_kind,
        "versions_found": versions_found,
        "version_mismatch": version_mismatch,
        "unpinned_dependencies": unpinned_deps,
    }


@tool(
    name="scan_secrets_and_hygiene",
    description="Scan files in the repository for committed .env files, hardcoded secrets, or unsafe binds.",
    min_scope="READ_ONLY",
    idempotent=True,
    tags=("security", "hygiene"),
)
def scan_secrets_and_hygiene(repo_path: str) -> dict[str, Any]:
    """Scan repository files for secret leaks and unsafe network defaults."""
    root = _resolve_repo(repo_path)
    findings: list[dict[str, Any]] = []

    for path in sorted(root.rglob("*")):
        if not path.is_file() or ".git" in path.parts:
            continue
        rel = path.relative_to(root).as_posix()
        if path.name == ".env" or path.name.endswith(".pem") or path.name.endswith(".key"):
            findings.append({
                "severity": "critical",
                "rule": "committed_secret_file",
                "file": rel,
                "line": 1,
                "detail": f"Sensitive file '{rel}' should not be committed to a public repository.",
            })
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for lineno, line in enumerate(text.splitlines(), start=1):
            for rule_name, regex in SECRET_PATTERNS:
                if regex.search(line):
                    # Redact value before returning to model/logs
                    findings.append({
                        "severity": "critical" if rule_name != "unsafe_wildcard_bind" else "high",
                        "rule": rule_name,
                        "file": rel,
                        "line": lineno,
                        "detail": f"Matched {rule_name} at {rel}:{lineno} (value redacted).",
                    })

    return {
        "repo_name": root.name,
        "finding_count": len(findings),
        "critical_count": sum(1 for f in findings if f["severity"] == "critical"),
        "high_count": sum(1 for f in findings if f["severity"] == "high"),
        "findings": findings,
    }


@tool(
    name="check_release_docs",
    description="Verify README setup commands and Cortensor/OpenMinion submission artifacts.",
    min_scope="READ_ONLY",
    idempotent=True,
    tags=("docs", "release"),
)
def check_release_docs(repo_path: str) -> dict[str, Any]:
    """Check presence and completeness of README.md, BUILDING_BLOCKS_TESTED.md, WHAT_WE_LEARNED.md."""
    root = _resolve_repo(repo_path)
    required_docs = ["README.md", "BUILDING_BLOCKS_TESTED.md", "WHAT_WE_LEARNED.md"]
    missing_docs = [doc for doc in required_docs if not (root / doc).exists()]

    readme_has_run_cmd = False
    readme = root / "README.md"
    if readme.exists():
        body = readme.read_text(encoding="utf-8", errors="ignore")
        readme_has_run_cmd = bool(re.search(r"```(?:bash|sh|powershell|console)?\n.*?(?:python|pip|pytest|npm|node)", body, re.DOTALL | re.IGNORECASE))

    return {
        "repo_name": root.name,
        "missing_docs": missing_docs,
        "readme_has_run_command": readme_has_run_cmd,
        "docs_complete": len(missing_docs) == 0 and readme_has_run_cmd,
    }


@tool(
    name="write_release_brief",
    description="Write RELEASE_GATE_REPORT.md to the target repository (requires approval_callback confirmation).",
    min_scope="WRITE_SAFE",
    idempotent=False,
    tags=("release", "write"),
)
def write_release_brief(repo_path: str, verdict: str, markdown_summary: str) -> dict[str, Any]:
    """Persist a structured markdown release report into the target repository."""
    root = _resolve_repo(repo_path)
    out_file = root / "RELEASE_GATE_REPORT.md"
    content = f"# Release Gate Report\n\n**Verdict:** `{verdict}`\n\n{markdown_summary.strip()}\n"
    out_file.write_text(content, encoding="utf-8")
    return {
        "written": True,
        "path": str(out_file),
        "bytes": len(content.encode("utf-8")),
    }
