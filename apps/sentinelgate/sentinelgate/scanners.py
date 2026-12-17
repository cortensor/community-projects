"""Deterministic security, secret, IaC, and migration analyzers.

These pure-Python analyzers run locally with zero external API dependencies and
are exposed to OpenMinion agents via `@tool(min_scope="READ_ONLY", idempotent=True)`
so every AI verdict is grounded in verifiable, deterministic evidence.
"""

from __future__ import annotations

import re
from typing import Iterable

from .models import SecurityFinding

SECRET_PATTERNS: list[tuple[str, str, str]] = [
    (
        "AWS_ACCESS_KEY",
        r"AKIA[0-9A-Z]{16}",
        "Hardcoded AWS Access Key ID detected. Rotate immediately and load via vault/env.",
    ),
    (
        "STRIPE_LIVE_KEY",
        r"sk_live_[0-9a-zA-Z]{16,}",
        "Hardcoded Stripe live secret key detected. Revoke key and inject via secret manager.",
    ),
    (
        "GENERIC_PRIVATE_KEY",
        r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----",
        "Embedded private cryptographic key in source diff.",
    ),
    (
        "HARDCODED_TOKEN",
        r"(?i)(?:api_key|secret_key|auth_token|password)\s*[:=]\s*['\"][A-Za-z0-9_\-]{12,}['\"]",
        "Hardcoded credential or API token assigned directly in source code.",
    ),
]

INJECTION_PATTERNS: list[tuple[str, str, str, str]] = [
    (
        "SQL_INTERPOLATION",
        "CRITICAL",
        r"(?i)(?:execute|query)\(\s*f['\"].*(?:SELECT|INSERT|UPDATE|DELETE).*\{.*\}.*['\"]",
        "F-string SQL interpolation detected; use parameterized queries instead.",
    ),
    (
        "SHELL_TRUE_EXEC",
        "HIGH",
        r"subprocess\.(?:run|Popen|call)\([^)]*shell\s*=\s*True",
        "Subprocess invoked with shell=True; pass argument list with shell=False.",
    ),
    (
        "DYNAMIC_EVAL",
        "HIGH",
        r"\b(?:eval|exec)\s*\(",
        "Dynamic eval/exec call detected; replace with safe parser or allowlist.",
    ),
]

MIGRATION_PATTERNS: list[tuple[str, str, str, str]] = [
    (
        "DROP_TABLE",
        "CRITICAL",
        r"(?i)\bDROP\s+TABLE\b",
        "Destructive DROP TABLE migration requires explicit backup verification and human approval.",
    ),
    (
        "TRUNCATE_TABLE",
        "CRITICAL",
        r"(?i)\bTRUNCATE\s+TABLE\b",
        "Destructive TRUNCATE TABLE operation wipes production rows irreversibly.",
    ),
    (
        "DELETE_WITHOUT_WHERE",
        "HIGH",
        r"(?i)\bDELETE\s+FROM\s+[a-zA-Z0-9_.\"`]+\s*;",
        "Unbounded DELETE FROM without WHERE clause detected.",
    ),
    (
        "LOCKING_ALTER",
        "MEDIUM",
        r"(?i)\bALTER\s+TABLE\b.*\b(?:DROP\s+COLUMN|ALTER\s+COLUMN)\b",
        "Schema-locking ALTER TABLE may cause production downtime without expand/contract rollout.",
    ),
]

IAC_PATTERNS: list[tuple[str, str, str, str]] = [
    (
        "DOCKER_ROOT_USER",
        "MEDIUM",
        r"(?im)^\s*USER\s+root\s*$",
        "Container runs explicitly as root; switch to a non-root service user.",
    ),
    (
        "K8S_PRIVILEGED",
        "CRITICAL",
        r"(?im)^\s*privileged\s*:\s*true\s*$",
        "Kubernetes pod/container requests privileged: true (host escape risk).",
    ),
    (
        "UNPINNED_LATEST",
        "MEDIUM",
        r"(?im)^\s*(?:FROM|image:)\s+[^\s:]+:latest\b",
        "Unpinned :latest container image breaks reproducible supply-chain builds.",
    ),
    (
        "WILDCARD_CORS",
        "MEDIUM",
        r"allow_origins\s*=\s*\[\s*['\"]\*['\"]\s*\].*allow_credentials\s*=\s*True",
        "Wildcard CORS with allow_credentials=True enables cross-origin credential theft.",
    ),
]


def _iter_file_blocks(payload: str) -> Iterable[tuple[str, list[tuple[int, str]]]]:
    """Split a unified diff or multi-file snippet into (file_path, [(line_no, text)])."""

    current_file = "release_bundle.txt"
    blocks: dict[str, list[tuple[int, str]]] = {current_file: []}
    line_no = 0
    for raw_line in payload.splitlines():
        if raw_line.startswith("+++ b/"):
            current_file = raw_line[6:].strip() or current_file
            blocks.setdefault(current_file, [])
            line_no = 0
            continue
        if raw_line.startswith("# FILE:"):
            current_file = raw_line.split(":", 1)[1].strip() or current_file
            blocks.setdefault(current_file, [])
            line_no = 0
            continue
        line_no += 1
        # Ignore removed diff lines when scanning for introduced vulnerabilities
        if raw_line.startswith("-") and not raw_line.startswith("---"):
            continue
        cleaned = raw_line[1:] if raw_line.startswith("+") else raw_line
        blocks[current_file].append((line_no, cleaned))

    for fname, lines in blocks.items():
        if lines:
            yield fname, lines


def scan_secrets(payload: str) -> list[SecurityFinding]:
    """Deterministically detect leaked credentials, tokens, and private keys."""

    findings: list[SecurityFinding] = []
    idx = 1
    for file_path, lines in _iter_file_blocks(payload):
        for line_no, text in lines:
            for rule_id, pattern, remediation in SECRET_PATTERNS:
                if re.search(pattern, text):
                    findings.append(
                        SecurityFinding(
                            id=f"SEC-{idx:03d}",
                            category="SECRET_LEAK",
                            severity="CRITICAL",
                            file_path=file_path,
                            line=line_no,
                            title=f"Secret leak pattern ({rule_id})",
                            evidence=text.strip()[:140],
                            remediation=remediation,
                            deterministic=True,
                        )
                    )
                    idx += 1
    return findings


def scan_code_and_iac(payload: str) -> list[SecurityFinding]:
    """Deterministically detect injection flaws, IaC privilege escalations, and supply-chain risks."""

    findings: list[SecurityFinding] = []
    idx = 1
    for file_path, lines in _iter_file_blocks(payload):
        full_text = "\n".join(t for _, t in lines)
        for line_no, text in lines:
            for rule_id, severity, pattern, remediation in INJECTION_PATTERNS:
                if re.search(pattern, text):
                    findings.append(
                        SecurityFinding(
                            id=f"INJ-{idx:03d}",
                            category="INJECTION",
                            severity=severity,  # type: ignore[arg-type]
                            file_path=file_path,
                            line=line_no,
                            title=f"Injection / unsafe execution ({rule_id})",
                            evidence=text.strip()[:140],
                            remediation=remediation,
                            deterministic=True,
                        )
                    )
                    idx += 1

            for rule_id, severity, pattern, remediation in IAC_PATTERNS:
                if re.search(pattern, text):
                    cat = (
                        "SUPPLY_CHAIN"
                        if rule_id == "UNPINNED_LATEST"
                        else "PRIVILEGE_ESCALATION"
                    )
                    findings.append(
                        SecurityFinding(
                            id=f"IAC-{idx:03d}",
                            category=cat,  # type: ignore[arg-type]
                            severity=severity,  # type: ignore[arg-type]
                            file_path=file_path,
                            line=line_no,
                            title=f"Infrastructure / policy violation ({rule_id})",
                            evidence=text.strip()[:140],
                            remediation=remediation,
                            deterministic=True,
                        )
                    )
                    idx += 1

        # Cross-line CORS check
        if re.search(
            r"allow_origins\s*=\s*\[\s*['\"]\*['\"]\s*\].*allow_credentials\s*=\s*True",
            full_text,
            re.DOTALL,
        ):
            findings.append(
                SecurityFinding(
                    id=f"IAC-{idx:03d}",
                    category="PRIVILEGE_ESCALATION",
                    severity="HIGH",
                    file_path=file_path,
                    line=1,
                    title="Wildcard CORS with credentials enabled",
                    evidence="allow_origins=['*'] combined with allow_credentials=True",
                    remediation="Restrict allow_origins to explicit trusted frontend origins.",
                    deterministic=True,
                )
            )
            idx += 1

    return findings


def scan_migrations(payload: str) -> list[SecurityFinding]:
    """Deterministically detect destructive or downtime-inducing database migrations."""

    findings: list[SecurityFinding] = []
    idx = 1
    for file_path, lines in _iter_file_blocks(payload):
        for line_no, text in lines:
            for rule_id, severity, pattern, remediation in MIGRATION_PATTERNS:
                if re.search(pattern, text):
                    findings.append(
                        SecurityFinding(
                            id=f"MIG-{idx:03d}",
                            category="DESTRUCTIVE_MIGRATION",
                            severity=severity,  # type: ignore[arg-type]
                            file_path=file_path,
                            line=line_no,
                            title=f"Database migration hazard ({rule_id})",
                            evidence=text.strip()[:140],
                            remediation=remediation,
                            deterministic=True,
                        )
                    )
                    idx += 1
    return findings


def compute_deterministic_risk(findings: list[SecurityFinding]) -> tuple[int, str]:
    """Compute a reproducible 0-100 risk score and baseline gate decision."""

    weights = {"CRITICAL": 35, "HIGH": 20, "MEDIUM": 10, "LOW": 4, "INFO": 1}
    score = min(100, sum(weights.get(f.severity, 5) for f in findings))
    has_critical_secret_or_inj = any(
        f.severity == "CRITICAL"
        and f.category in {"SECRET_LEAK", "INJECTION", "PRIVILEGE_ESCALATION"}
        for f in findings
    )
    has_migration_or_high = any(
        f.category == "DESTRUCTIVE_MIGRATION" or f.severity == "HIGH"
        for f in findings
    )
    if has_critical_secret_or_inj or score >= 70:
        return score, "BLOCK"
    if has_migration_or_high or score >= 25:
        return score, "REQUIRE_HUMAN_APPROVAL"
    return score, "APPROVE"


def generate_remediation_patch(findings: list[SecurityFinding]) -> str:
    """Synthesize a structured, reviewable remediation checklist & patch diff."""

    if not findings:
        return "# No security or policy remediations required. Release candidate is clean."

    lines = [
        "# SentinelGate Remediation Patch Plan (WRITE_SAFE Approved Artifact)",
        f"# Findings addressed: {len(findings)}",
        "",
    ]
    for f in findings:
        lines.append(f"## [{f.severity}] {f.id} — {f.title}")
        lines.append(f"- File: `{f.file_path}` (line {f.line or 1})")
        lines.append(f"- Evidence: `{f.evidence}`")
        lines.append(f"- Fix: {f.remediation}")
        lines.append("")
    return "\n".join(lines)
