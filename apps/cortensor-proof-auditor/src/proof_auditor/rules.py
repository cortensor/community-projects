from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable, List, Tuple

from proof_auditor.schemas import AuditScorecard, Finding, Severity

SECRET_PATTERNS: List[Tuple[str, str, re.Pattern[str]]] = [
    (
        "PA-SEC-001",
        "Potential OpenAI/API key literal detected",
        re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    ),
    (
        "PA-SEC-002",
        "Potential GitHub personal access token detected",
        re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
    ),
    (
        "PA-SEC-003",
        "Hardcoded Bearer token detected",
        re.compile(r"Bearer\s+[A-Za-z0-9._-]{24,}"),
    ),
]

RISK_PATTERNS: List[Tuple[str, Severity, str, re.Pattern[str], str]] = [
    (
        "PA-PERM-001",
        Severity.HIGH,
        "Unrestricted shell execution pattern without explicit allowlist",
        re.compile(r"\bsubprocess\.(?:run|Popen|call)\([^)]*shell\s*=\s*True"),
        "Avoid shell=True in agent tools; use argv lists and an explicit command allowlist.",
    ),
    (
        "PA-PERM-002",
        Severity.MEDIUM,
        "Dynamic eval/exec call inside agent tool code",
        re.compile(r"\b(?:eval|exec)\s*\("),
        "Replace eval/exec with structured parsers or Pydantic schema validation.",
    ),
    (
        "PA-CORT-001",
        Severity.MEDIUM,
        "Cortensor router URL uses unencrypted HTTP on non-localhost host",
        re.compile(r"http://(?!localhost\b|127\.0\.0\.1\b|\[::1\])[A-Za-z0-9.-]+(?::\d+)?/api/v1/completions"),
        "Use HTTPS for remote Cortensor router endpoints or restrict HTTP to localhost.",
    ),
]

SCANNABLE_EXTS = {".py", ".json", ".jsonl", ".yaml", ".yml", ".toml", ".env", ".md", ".txt"}
SKIP_DIRS = {".git", ".venv", "venv", "__pycache__", "node_modules", ".pytest_cache"}


def _redact(text: str) -> str:
    if len(text) <= 12:
        return "[REDACTED]"
    return f"{text[:6]}...{text[-4:]}"


def iter_scannable_files(root: Path) -> Iterable[Path]:
    if root.is_file():
        yield root
        return
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.suffix.lower() in SCANNABLE_EXTS or path.name.startswith(".env"):
            yield path


def scan_workspace(target: str | Path) -> AuditScorecard:
    root = Path(target).resolve()
    findings: List[Finding] = []
    files_scanned = 0

    for file_path in iter_scannable_files(root):
        files_scanned += 1
        rel = str(file_path.relative_to(root)) if root.is_dir() else file_path.name
        try:
            content = file_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        for lineno, line in enumerate(content.splitlines(), start=1):
            for rule_id, summary, pattern in SECRET_PATTERNS:
                m = pattern.search(line)
                if m:
                    findings.append(
                        Finding(
                            rule_id=rule_id,
                            severity=Severity.CRITICAL,
                            file_path=rel,
                            line_number=lineno,
                            summary=summary,
                            evidence=_redact(m.group(0)),
                            remediation="Remove literal credential and load it from environment variables or a secret manager.",
                        )
                    )
            for rule_id, severity, summary, pattern, remediation in RISK_PATTERNS:
                m = pattern.search(line)
                if m:
                    findings.append(
                        Finding(
                            rule_id=rule_id,
                            severity=severity,
                            file_path=rel,
                            line_number=lineno,
                            summary=summary,
                            evidence=m.group(0)[:80],
                            remediation=remediation,
                        )
                    )

    penalties = {
        Severity.CRITICAL: 35,
        Severity.HIGH: 20,
        Severity.MEDIUM: 10,
        Severity.LOW: 5,
        Severity.INFO: 0,
    }
    score = max(0, 100 - sum(penalties[f.severity] for f in findings))
    has_critical = any(f.severity == Severity.CRITICAL for f in findings)
    passed = (score >= 70) and not has_critical

    recommendations = sorted({f.remediation for f in findings})
    if not recommendations:
        recommendations = ["Workspace passed deterministic secret, permission, and Cortensor endpoint hygiene checks."]

    return AuditScorecard(
        target_path=str(root),
        files_scanned=files_scanned,
        score=score,
        passed=passed,
        findings=findings,
        recommendations=recommendations,
    )
