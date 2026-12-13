"""Read-only OpenMinion @tool verifying Python imports via safe AST inspection."""

from __future__ import annotations

from pathlib import Path

from openminion import tool

from driftguard.domain.models import EvidenceRecord, VerdictStatus
from driftguard.domain.python_symbol_inspector import inspect_python_source
from driftguard.tools.path_sandbox import SandboxViolationError, resolve_repo_path


def _resolve_module_file(repo_root: Path, module_path: str) -> Path | None:
    normalized = module_path.strip().replace("\\", "/")
    if normalized.endswith(".py"):
        candidate = resolve_repo_path(repo_root, normalized)
        return candidate if candidate.is_file() else None

    dotted = normalized.replace(".", "/")
    for base in ("src", ""):
        prefix = f"{base}/{dotted}".lstrip("/")
        for suffix in ("/__init__.py", ".py"):
            candidate = resolve_repo_path(repo_root, f"{prefix}{suffix}")
            if candidate.is_file():
                return candidate
    return None


@tool(min_scope="READ_ONLY", idempotent=True)
def verify_python_symbol(
    repo_path: str,
    module_name_or_path: str,
    symbol_name: str,
    claim_id: str,
) -> str:
    """Verify via AST whether symbol_name is exported by module_name_or_path."""
    root = Path(repo_path).resolve()
    try:
        mod_file = _resolve_module_file(root, module_name_or_path)
    except SandboxViolationError as exc:
        return EvidenceRecord(
            claim_id=claim_id,
            status=VerdictStatus.INCONCLUSIVE,
            expected=f"{module_name_or_path}:{symbol_name}",
            actual=str(exc),
            verifier_tool="verify_python_symbol",
        ).model_dump_json(indent=2)

    if mod_file is None:
        return EvidenceRecord(
            claim_id=claim_id,
            status=VerdictStatus.DRIFT,
            expected=f"{module_name_or_path}:{symbol_name}",
            actual=f"Module source not found for {module_name_or_path!r}.",
            verifier_tool="verify_python_symbol",
        ).model_dump_json(indent=2)

    exports = inspect_python_source(mod_file.read_text(encoding="utf-8", errors="replace"))
    found = exports.has_symbol(symbol_name.strip())
    available = sorted(exports.all_exports or exports.lazy_exports or exports.definitions)[:12]
    actual = (
        f"Symbol '{symbol_name}' found in {mod_file.relative_to(root).as_posix()}."
        if found
        else f"Symbol '{symbol_name}' missing in {mod_file.relative_to(root).as_posix()}; available={available}"
    )
    return EvidenceRecord(
        claim_id=claim_id,
        status=VerdictStatus.VERIFIED if found else VerdictStatus.DRIFT,
        expected=f"{module_name_or_path}:{symbol_name}",
        actual=actual,
        verifier_tool="verify_python_symbol",
    ).model_dump_json(indent=2)
