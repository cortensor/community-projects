"""Pure-Python deterministic AST/file verifier that blocks fabricated LLM release claims."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path

from release_guard.models import (
    AuditReport,
    AuditVerdict,
    GateFailure,
    GateResult,
    VerificationStatus,
)

CLI_FLAG_RE = re.compile(r"(?<![A-Za-z0-9_])--[a-z][a-z0-9-]{1,48}")
SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"AIza[0-9A-Za-z_-]{20,}"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
)
SKIP_DIRS = {
    ".git",
    ".venv",
    "__pycache__",
    ".pytest_cache",
    "node_modules",
    ".openminion",
    ".openminion_home",
    ".probe_home",
    "_work",
    "build",
    "dist",
}


@dataclass(frozen=True)
class RepoIndex:
    """Deterministic ground-truth facts extracted from disk without any LLM."""

    root: Path
    files: dict[str, int]
    symbols: dict[str, set[str]]
    cli_flags: dict[str, set[str]]
    secret_hits: list[str]


def normalize_rel_path(rel_path: str) -> str:
    norm = rel_path.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    return norm


def _resolve_repo_path(repo_root: Path, rel_path: str) -> Path | None:
    candidate = (repo_root / normalize_rel_path(rel_path)).resolve()
    try:
        candidate.relative_to(repo_root.resolve())
    except ValueError:
        return None
    return candidate


def _extract_ast_symbols(source: str) -> set[str]:
    found: set[str] = set()
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return found

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            found.add(node.name)
            if isinstance(node, ast.ClassDef):
                for child in node.body:
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        found.add(f"{node.name}.{child.name}")
    return found


def _extract_python_cli_flags(source: str) -> set[str]:
    """Extract '--flag' tokens only from executable Python string literals, ignoring comments/docstrings."""
    found: set[str] = set()
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set(CLI_FLAG_RE.findall(source))

    docstring_nodes: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if (
                node.body
                and isinstance(node.body[0], ast.Expr)
                and isinstance(node.body[0].value, ast.Constant)
                and isinstance(node.body[0].value.value, str)
            ):
                docstring_nodes.add(id(node.body[0].value))

    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) in docstring_nodes:
                continue
            found.update(CLI_FLAG_RE.findall(node.value))
    return found


def index_repository(repo_root: Path) -> RepoIndex:
    """Walk ``repo_root`` once and extract deterministic file, AST symbol, CLI flag, and secret facts."""
    root = repo_root.resolve()
    files: dict[str, int] = {}
    symbols: dict[str, set[str]] = {}
    cli_flags: dict[str, set[str]] = {}
    secret_hits: list[str] = []

    for path in sorted(root.rglob("*")):
        if any(part in SKIP_DIRS or part.endswith(".egg-info") for part in path.parts):
            continue
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            files[rel] = 0
            continue
        lines = text.splitlines()
        files[rel] = len(lines)
        if path.suffix == ".py":
            symbols[rel] = _extract_ast_symbols(text)
            flags = _extract_python_cli_flags(text)
        else:
            flags = set(CLI_FLAG_RE.findall(text))
        if flags:
            cli_flags[rel] = flags
        for pat in SECRET_PATTERNS:
            if pat.search(text):
                secret_hits.append(rel)
                break

    return RepoIndex(
        root=root,
        files=files,
        symbols=symbols,
        cli_flags=cli_flags,
        secret_hits=secret_hits,
    )


def verify_audit_report(
    repo_root: Path,
    report: AuditReport,
    *,
    provider: str,
    model: str,
    run_id: str | None = None,
    session_id: str | None = None,
    approval_events: list[dict[str, object]] | None = None,
    tool_calls: list[str] | None = None,
    seal_approved: bool = False,
    seal_token: str | None = None,
    require_claims: bool = True,
) -> GateResult:
    """Verify every claim in ``report`` against ground-truth disk & AST facts."""
    idx = index_repository(repo_root)
    failures: list[GateFailure] = []
    verified = 0

    for hit in idx.secret_hits:
        failures.append(
            GateFailure(
                claim_id="SCAN",
                code="SECRET_PATTERN_FOUND",
                detail=f"Potential secret pattern matched inside repository file: {hit}",
            )
        )

    if report.proposed_verdict != AuditVerdict.PASS:
        failures.append(
            GateFailure(
                claim_id="REPORT",
                code="AGENT_PROPOSED_FAIL",
                detail=f"Agent proposed verdict={report.proposed_verdict.value}: {report.summary}",
            )
        )

    if require_claims and not report.claims:
        failures.append(
            GateFailure(
                claim_id="REPORT",
                code="EMPTY_CLAIMS",
                detail="Zero verifiable claims submitted; cannot approve ungrounded release summary.",
            )
        )

    for claim in report.claims:
        norm_rel = normalize_rel_path(claim.file_path)
        resolved = _resolve_repo_path(idx.root, norm_rel)
        if resolved is None:
            failures.append(
                GateFailure(
                    claim_id=claim.claim_id,
                    code="PATH_ESCAPE",
                    detail=f"Path escapes target repository: {claim.file_path}",
                )
            )
            continue
        if norm_rel not in idx.files:
            failures.append(
                GateFailure(
                    claim_id=claim.claim_id,
                    code="MISSING_FILE",
                    detail=f"Claimed file does not exist: {norm_rel}",
                )
            )
            continue

        max_lines = idx.files[norm_rel]
        if claim.start_line is not None or claim.end_line is not None:
            s = claim.start_line or 1
            e = claim.end_line or s
            if s < 1 or e < s or e > max_lines:
                failures.append(
                    GateFailure(
                        claim_id=claim.claim_id,
                        code="INVALID_LINE_RANGE",
                        detail=f"{norm_rel}:{s}-{e} out of range (1..{max_lines})",
                    )
                )
                continue

        if claim.claim_type == "symbol":
            sym = (claim.symbol_name or "").strip()
            known = idx.symbols.get(norm_rel, set())
            if not sym or sym not in known:
                failures.append(
                    GateFailure(
                        claim_id=claim.claim_id,
                        code="MISSING_SYMBOL",
                        detail=f"Symbol '{sym}' not found in AST of {norm_rel}",
                    )
                )
                continue

        elif claim.claim_type == "cli_flag":
            flag = (claim.cli_flag or "").strip()
            known_flags = idx.cli_flags.get(norm_rel, set())
            if not flag or flag not in known_flags:
                failures.append(
                    GateFailure(
                        claim_id=claim.claim_id,
                        code="MISSING_CLI_FLAG",
                        detail=f"CLI flag '{flag}' not found in {norm_rel}",
                    )
                )
                continue

        verified += 1

    if not seal_approved:
        failures.append(
            GateFailure(
                claim_id="GATE",
                code="APPROVAL_DENIED",
                detail="Release seal tool was not explicitly approved by operator/policy callback.",
            )
        )

    status = VerificationStatus.APPROVED if not failures else VerificationStatus.REJECTED
    return GateResult(
        status=status,
        run_id=run_id,
        session_id=session_id,
        provider=provider,
        model=model,
        approval_events=list(approval_events or []),
        tool_calls=list(tool_calls or []),
        failures=failures,
        verified_claims=verified,
        total_claims=len(report.claims),
        report=report,
        seal_token=seal_token if status == VerificationStatus.APPROVED else None,
    )
