"""OpenMinion @tool definitions for MinionAudit (read-only evidence + write-gated export)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from openminion import tool

from minion_audit.models import ScanReport
from minion_audit.scanner import scan_repository


def build_audit_tools(
    target_root: Path,
    report_dest: Path | None = None,
) -> tuple[list[Any], dict[str, Any]]:
    """Build scoped OpenMinion @tool callables bound to one audit target.

    Returns ``(tools, state)`` where ``state`` records deterministic scan evidence
    and write-tool invocation receipts so application code can inspect exact tool
    grounding independently of model prose.
    """
    resolved_root = target_root.resolve()
    resolved_report_dest = report_dest.resolve() if report_dest is not None else None
    state: dict[str, Any] = {
        "scan_report": None,
        "files_inspected": [],
        "report_written_path": None,
        "report_markdown_template": None,
    }

    def _safe_resolve(relative_path: str) -> Path:
        base = resolved_root if resolved_root.is_dir() else resolved_root.parent
        candidate = (base / relative_path).resolve()
        try:
            candidate.relative_to(base)
        except ValueError as exc:
            raise ValueError(
                f"Path {relative_path!r} escapes target workspace boundary"
            ) from exc
        return candidate

    @tool(
        name="scan_repository_findings",
        min_scope="READ_ONLY",
        idempotent=True,
        tags=("audit", "security", "read_only"),
    )
    def scan_repository_findings(max_findings: int = 20) -> str:
        """Scan the target OpenMinion/Cortensor repository and return deterministic JSON findings."""
        report: ScanReport = scan_repository(resolved_root)
        state["scan_report"] = report
        limited = report.findings[: max(1, min(max_findings, 50))]
        payload = {
            "target": report.target,
            "files_scanned": report.files_scanned,
            "python_files_scanned": report.python_files_scanned,
            "config_files_scanned": report.config_files_scanned,
            "readiness_score": report.readiness_score,
            "severity_counts": report.severity_counts,
            "findings": [f.model_dump() for f in limited],
        }
        return json.dumps(payload, ensure_ascii=True)

    @tool(
        name="inspect_file_excerpt",
        min_scope="READ_ONLY",
        idempotent=True,
        tags=("audit", "read_only"),
    )
    def inspect_file_excerpt(
        relative_path: str,
        start_line: int = 1,
        end_line: int = 40,
    ) -> str:
        """Read a bounded line excerpt from a file inside the target repository."""
        target_file = _safe_resolve(relative_path)
        if not target_file.is_file():
            return json.dumps({"error": f"File not found: {relative_path}"})
        lines = target_file.read_text(encoding="utf-8", errors="replace").splitlines()
        lo = max(1, start_line)
        hi = min(len(lines), max(lo, end_line))
        excerpt = [f"{idx}: {lines[idx - 1]}" for idx in range(lo, hi + 1)]
        state["files_inspected"].append(relative_path)
        return json.dumps(
            {
                "file_path": relative_path,
                "start_line": lo,
                "end_line": hi,
                "total_lines": len(lines),
                "excerpt": "\n".join(excerpt)[:3000],
            },
            ensure_ascii=True,
        )

    @tool(
        name="inspect_agents_config",
        min_scope="READ_ONLY",
        idempotent=True,
        tags=("audit", "cortensor", "read_only"),
    )
    def inspect_agents_config(relative_path: str = "agents.json") -> str:
        """Inspect an agents.json file with secret values redacted."""
        target_file = _safe_resolve(relative_path)
        if not target_file.is_file():
            return json.dumps({"error": f"Config not found: {relative_path}"})
        try:
            data = json.loads(target_file.read_text(encoding="utf-8", errors="replace"))
        except json.JSONDecodeError as exc:
            return json.dumps({"error": f"Invalid JSON in {relative_path}: {exc}"})

        # Redact any non-empty api_key fields before returning to the model
        redacted = json.loads(json.dumps(data))
        providers = redacted.get("providers")
        if isinstance(providers, dict):
            for pcfg in providers.values():
                if isinstance(pcfg, dict) and pcfg.get("api_key"):
                    pcfg["api_key"] = "<REDACTED_NON_EMPTY_SECRET>"
        agents = redacted.get("agents")
        if isinstance(agents, dict):
            for acfg in agents.values():
                if not isinstance(acfg, dict):
                    continue
                mc = acfg.get("model_connections")
                if isinstance(mc, dict):
                    for ccfg in mc.values():
                        ov = ccfg.get("provider_config_overrides") if isinstance(ccfg, dict) else None
                        if isinstance(ov, dict) and ov.get("api_key"):
                            ov["api_key"] = "<REDACTED_NON_EMPTY_SECRET>"
        return json.dumps(redacted, ensure_ascii=True)[:3500]

    @tool(
        name="write_audit_report",
        min_scope="WRITE_SAFE",
        idempotent=False,
        tags=("audit", "report", "write"),
    )
    def write_audit_report(executive_note: str) -> str:
        """Write the finalized Markdown audit report to the configured output path.

        Declared with min_scope="WRITE_SAFE", idempotent=False so OpenMinion's
        default action policy requires operator confirmation (approval_callback)
        before any file is written.
        """
        if resolved_report_dest is None:
            return json.dumps({"ok": False, "error": "No report output path configured."})
        base_md = state.get("report_markdown_template") or "# MinionAudit Report\n"
        final_md = f"{base_md.rstrip()}\n\n## Operator Executive Note\n\n{executive_note.strip()}\n"
        resolved_report_dest.parent.mkdir(parents=True, exist_ok=True)
        resolved_report_dest.write_text(final_md, encoding="utf-8")
        state["report_written_path"] = str(resolved_report_dest)
        return json.dumps(
            {
                "ok": True,
                "path": resolved_report_dest.name,
                "bytes_written": len(final_md.encode("utf-8")),
            },
            ensure_ascii=True,
        )

    tools: list[Any] = [
        scan_repository_findings,
        inspect_file_excerpt,
        inspect_agents_config,
    ]
    if resolved_report_dest is not None:
        tools.append(write_audit_report)
    return tools, state
