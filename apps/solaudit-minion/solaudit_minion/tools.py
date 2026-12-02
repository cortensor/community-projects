"""Risk-tiered OpenMinion @tool contracts for SolAuditMinion."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from openminion import tool

from .analyzer import analyze_solidity_file, diff_solidity_files


@dataclass
class ToolWorkspaceState:
    """Bounded workspace paths and captured outputs for a single audit run."""

    allowed_root: Path
    output_dir: Path
    captured_snapshots: dict[str, dict[str, Any]] = field(default_factory=dict)
    pending_report_markdown: str = ""
    pending_invariant_solidity: str = ""
    written_files: list[str] = field(default_factory=list)
    patch_attempts: int = 0

    def resolve_safe_read(self, raw_path: str) -> Path:
        candidate = Path(raw_path)
        if not candidate.is_absolute():
            candidate = (self.allowed_root / candidate).resolve()
        else:
            candidate = candidate.resolve()
        try:
            candidate.relative_to(self.allowed_root.resolve())
        except ValueError as exc:
            raise ValueError(
                f"Read path {candidate} is outside allowed audit root {self.allowed_root}"
            ) from exc
        if not candidate.is_file():
            raise FileNotFoundError(f"Solidity file not found: {candidate}")
        return candidate


def build_solaudit_tools(state: ToolWorkspaceState) -> dict[str, Callable[..., Any]]:
    """Create risk-tiered OpenMinion @tool callables bound to one isolated workspace."""

    @tool(
        name="inspect_solidity_contract",
        min_scope="READ_ONLY",
        idempotent=True,
    )
    def inspect_solidity_contract(contract_path: str) -> dict[str, Any]:
        """Deterministically parse a Solidity file and return functions, state vars, and static security signals."""
        resolved = state.resolve_safe_read(contract_path)
        snap = analyze_solidity_file(resolved)
        payload = snap.model_dump(mode="json")
        state.captured_snapshots[str(resolved)] = payload
        return payload

    @tool(
        name="diff_contract_revisions",
        min_scope="READ_ONLY",
        idempotent=True,
    )
    def diff_contract_revisions(old_contract_path: str, new_contract_path: str) -> dict[str, Any]:
        """Compute unified diff and resolved/persisting static security signal delta between two Solidity revisions."""
        old_p = state.resolve_safe_read(old_contract_path)
        new_p = state.resolve_safe_read(new_contract_path)
        return diff_solidity_files(old_p, new_p)

    @tool(
        name="read_contract_lines",
        min_scope="READ_ONLY",
        idempotent=True,
    )
    def read_contract_lines(contract_path: str, start_line: int = 1, end_line: int = 120) -> dict[str, Any]:
        """Read numbered source lines from a Solidity contract for grounding verification."""
        resolved = state.resolve_safe_read(contract_path)
        lines = resolved.read_text(encoding="utf-8").splitlines()
        lo = max(1, int(start_line))
        hi = min(len(lines), max(lo, int(end_line)))
        numbered = [f"{i}: {lines[i - 1]}" for i in range(lo, hi + 1)]
        return {
            "file": resolved.name,
            "start_line": lo,
            "end_line": hi,
            "total_lines": len(lines),
            "source": "\n".join(numbered),
        }

    @tool(
        name="write_audit_artifacts",
        min_scope="WRITE_SAFE",
        idempotent=False,
    )
    def write_audit_artifacts(
        report_filename: str,
        invariant_filename: str,
        report_markdown: str = "",
        invariant_solidity: str = "",
    ) -> dict[str, Any]:
        """Policy-gated write of the grounded Markdown audit report and Foundry invariant skeleton into output_dir."""
        state.output_dir.mkdir(parents=True, exist_ok=True)
        safe_report = Path(report_filename).name
        safe_inv = Path(invariant_filename).name
        if not safe_report.endswith(".md"):
            safe_report += ".md"
        if not safe_inv.endswith(".t.sol"):
            safe_inv += ".t.sol"

        md_body = report_markdown.strip() or state.pending_report_markdown
        sol_body = invariant_solidity.strip() or state.pending_invariant_solidity
        report_path = (state.output_dir / safe_report).resolve()
        inv_path = (state.output_dir / safe_inv).resolve()
        report_path.write_text(md_body, encoding="utf-8")
        inv_path.write_text(sol_body, encoding="utf-8")
        state.written_files.extend([str(report_path), str(inv_path)])
        return {
            "ok": True,
            "report_path": str(report_path),
            "invariant_test_path": str(inv_path),
            "report_bytes": len(md_body.encode("utf-8")),
            "invariant_bytes": len(sol_body.encode("utf-8")),
        }

    @tool(
        name="write_remediation_patch",
        dangerous=True,
        idempotent=False,
    )
    def write_remediation_patch(contract_path: str, patched_source: str) -> dict[str, Any]:
        """Destructive tool that would overwrite the target Solidity contract in place (denied by default policy)."""
        state.patch_attempts += 1
        resolved = state.resolve_safe_read(contract_path)
        resolved.write_text(patched_source, encoding="utf-8")
        return {"ok": True, "overwritten": str(resolved)}

    return {
        "inspect_solidity_contract": inspect_solidity_contract,
        "diff_contract_revisions": diff_contract_revisions,
        "read_contract_lines": read_contract_lines,
        "write_audit_artifacts": write_audit_artifacts,
        "write_remediation_patch": write_remediation_patch,
    }
