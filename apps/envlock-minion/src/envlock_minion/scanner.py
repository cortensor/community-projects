"""Deterministic .env secret-leak, .gitignore, and config-drift scanner and remediator."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

SECRET_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    ("openai_like_key", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), "HIGH"),
    ("github_pat", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), "HIGH"),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "HIGH"),
    ("private_key_header", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "CRITICAL"),
    ("jwt_token", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"), "HIGH"),
    (
        "hardcoded_password",
        re.compile(r"(?i)^(?!#)[A-Z0-9_]*(?:PASSWORD|SECRET|API_KEY|TOKEN|PRIVATE_KEY)\s*=\s*['\"]?([^\s'\"#]{8,})['\"]?"),
        "MEDIUM",
    ),
]

PLACEHOLDER_HINTS = (
    "your_",
    "replace_me",
    "changeme",
    "example",
    "placeholder",
    "<",
    "xxxx",
    "todo",
)


@dataclass
class Finding:
    rule_id: str
    severity: str
    file: str
    line: int
    message: str
    key: str | None = None


def _is_placeholder(val: str) -> bool:
    low = val.strip().lower()
    if not low:
        return True
    return any(hint in low for hint in PLACEHOLDER_HINTS)


def parse_env_keys(path: Path) -> dict[str, tuple[int, str]]:
    """Return mapping of ENV_KEY -> (line_number, raw_value)."""
    keys: dict[str, tuple[int, str]] = {}
    if not path.exists():
        return keys
    for idx, raw_line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        key = k.strip()
        if key:
            keys[key] = (idx, v.strip())
    return keys


def _gitignore_covers_env(gitignore_path: Path) -> bool:
    if not gitignore_path.exists():
        return False
    for raw in gitignore_path.read_text(encoding="utf-8", errors="replace").splitlines():
        entry = raw.strip()
        if entry in {".env", ".env*", "*.env", "/.env", ".env.*"}:
            return True
    return False


def scan_repository(repo_path: str | Path) -> dict[str, Any]:
    """Deterministically inspect a repository for .env exposure, leaked tokens, and schema drift."""
    root = Path(repo_path).resolve()
    if not root.exists() or not root.is_dir():
        raise ValueError(f"Repository path does not exist or is not a directory: {root}")

    findings: list[Finding] = []
    env_file = root / ".env"
    example_file = root / ".env.example"
    gitignore_file = root / ".gitignore"

    env_keys = parse_env_keys(env_file)
    example_keys = parse_env_keys(example_file)

    # 1. Check .gitignore protection for .env
    if env_file.exists() and not _gitignore_covers_env(gitignore_file):
        findings.append(
            Finding(
                rule_id="ENV_NOT_GITIGNORED",
                severity="CRITICAL",
                file=".gitignore" if gitignore_file.exists() else ".env",
                line=1,
                message=".env file exists in repository root but is not ignored in .gitignore",
            )
        )

    # 2. Scan .env, .env.example, and docker-compose*.yml for leaked secrets
    candidate_files = [p for p in [env_file, example_file, root / "docker-compose.yml"] if p.exists()]
    for target in candidate_files:
        rel = target.relative_to(root).as_posix()
        for idx, line in enumerate(target.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            for rule_id, pattern, severity in SECRET_PATTERNS:
                m = pattern.search(stripped)
                if not m:
                    continue
                if rule_id == "hardcoded_password":
                    val = m.group(1)
                    if _is_placeholder(val):
                        continue
                    # Don't double-report if a stronger rule already matched this line
                    if any(
                        p.search(stripped)
                        for rid, p, _ in SECRET_PATTERNS
                        if rid != "hardcoded_password"
                    ):
                        continue
                # Secrets inside .env.example or docker-compose.yml are always critical leaks
                effective_sev = "CRITICAL" if rel != ".env" else severity
                key_name = stripped.split("=", 1)[0].strip() if "=" in stripped else None
                findings.append(
                    Finding(
                        rule_id=f"SECRET_{rule_id.upper()}",
                        severity=effective_sev,
                        file=rel,
                        line=idx,
                        key=key_name,
                        message=f"Potential credential ({rule_id}) detected in {rel}:{idx} (value redacted)",
                    )
                )

    # 3. Check drift between .env and .env.example
    missing_in_example = sorted(set(env_keys.keys()) - set(example_keys.keys()))
    for key in missing_in_example:
        line_no, _ = env_keys[key]
        findings.append(
            Finding(
                rule_id="DRIFT_MISSING_IN_EXAMPLE",
                severity="LOW",
                file=".env.example",
                line=line_no,
                key=key,
                message=f"Key {key} is present in .env but undocumented in .env.example",
            )
        )

    severity_rank = {"CRITICAL": 35, "HIGH": 25, "MEDIUM": 12, "LOW": 5}
    penalty = sum(severity_rank.get(f.severity, 5) for f in findings)
    score = max(0, 100 - penalty)

    return {
        "repo_path": str(root),
        "hygiene_score": score,
        "status": "PASS" if score >= 85 and not any(f.severity == "CRITICAL" for f in findings) else "FAIL",
        "env_exists": env_file.exists(),
        "example_exists": example_file.exists(),
        "gitignore_covers_env": _gitignore_covers_env(gitignore_file),
        "env_key_count": len(env_keys),
        "example_key_count": len(example_keys),
        "missing_in_example": missing_in_example,
        "finding_count": len(findings),
        "findings": [asdict(f) for f in findings],
    }


def build_remediation_plan(repo_path: str | Path) -> dict[str, Any]:
    """Generate a deterministic, non-destructive remediation plan without mutating disk."""
    report = scan_repository(repo_path)
    root = Path(report["repo_path"])
    env_keys = parse_env_keys(root / ".env")
    example_keys = parse_env_keys(root / ".env.example")

    all_keys = sorted(set(env_keys.keys()) | set(example_keys.keys()))
    scrubbed_lines = [
        "# Generated by EnvLock Minion — safe template with placeholder values only",
        *[f"{k}=REPLACE_ME_{k}" for k in all_keys],
    ]

    actions: list[str] = []
    needs_gitignore = report["env_exists"] and not report["gitignore_covers_env"]
    if needs_gitignore:
        actions.append("Append '.env' and '.env.*' (preserving '!.env.example') to .gitignore")

    has_example_leak = any(f["file"] == ".env.example" and f["rule_id"].startswith("SECRET_") for f in report["findings"])
    needs_example_update = bool(report["missing_in_example"]) or has_example_leak or (report["env_exists"] and not report["example_exists"])
    if needs_example_update:
        actions.append(f"Write scrubbed .env.example with {len(all_keys)} placeholder keys")

    return {
        "repo_path": str(root),
        "needs_gitignore_patch": needs_gitignore,
        "needs_example_rewrite": needs_example_update,
        "actions": actions,
        "scrubbed_example_preview": "\n".join(scrubbed_lines) + "\n",
    }


def apply_remediation_to_disk(
    repo_path: str | Path,
    *,
    patch_gitignore: bool = True,
    rewrite_example: bool = True,
) -> dict[str, Any]:
    """Apply safe remediation changes to .gitignore and .env.example (never modifies .env secrets)."""
    plan = build_remediation_plan(repo_path)
    root = Path(plan["repo_path"])
    modified: list[str] = []

    if patch_gitignore and plan["needs_gitignore_patch"]:
        gi = root / ".gitignore"
        existing = gi.read_text(encoding="utf-8", errors="replace") if gi.exists() else ""
        addition = "\n# Added by EnvLock Minion\n.env\n.env.*\n!.env.example\n"
        gi.write_text(existing.rstrip() + "\n" + addition.lstrip("\n"), encoding="utf-8")
        modified.append(".gitignore")

    if rewrite_example and plan["needs_example_rewrite"]:
        ex = root / ".env.example"
        ex.write_text(plan["scrubbed_example_preview"], encoding="utf-8")
        modified.append(".env.example")

    post_scan = scan_repository(root)
    return {
        "repo_path": str(root),
        "modified_files": modified,
        "post_hygiene_score": post_scan["hygiene_score"],
        "post_finding_count": post_scan["finding_count"],
        "gitignore_covers_env": post_scan["gitignore_covers_env"],
    }
