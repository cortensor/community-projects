"""OpenMinion @tool definitions for Runbook Sentinel."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from openminion import tool

from .analyzers import (
    analyze_ci_log,
    analyze_git_repo,
    inspect_openminion_config,
    verify_runbook_markdown,
)
from .evidence import EvidenceLedger


@dataclass(frozen=True)
class SentinelToolkit:
    """Bound OpenMinion @tool callables for one Runbook Sentinel session."""

    inspect_git_history: Callable[..., dict[str, Any]]
    triage_ci_log: Callable[..., dict[str, Any]]
    verify_runbook_commands: Callable[..., dict[str, Any]]
    probe_openminion_config: Callable[..., dict[str, Any]]
    verify_ledger_claims: Callable[..., dict[str, Any]]
    write_remediation_report: Callable[..., dict[str, Any]]

    @property
    def read_only_tools(self) -> list[Callable[..., Any]]:
        return [
            self.inspect_git_history,
            self.triage_ci_log,
            self.verify_runbook_commands,
            self.probe_openminion_config,
        ]


def _resolve_within(root: Path, raw_path: str) -> Path:
    resolved_root = root.expanduser().resolve()
    candidate = Path(raw_path).expanduser()
    if not candidate.is_absolute():
        candidate = (resolved_root / candidate).resolve()
    else:
        candidate = candidate.resolve()
    try:
        candidate.relative_to(resolved_root)
    except ValueError as exc:
        raise ValueError(
            f"Path {raw_path!r} escapes allowed root {str(resolved_root)!r}"
        ) from exc
    return candidate


def build_sentinel_toolkit(
    *,
    ledger: EvidenceLedger,
    repo_root: Path,
    default_ci_log: Path | None = None,
    default_config_path: Path | None = None,
    output_dir: Path | None = None,
) -> SentinelToolkit:
    """Construct path-confined OpenMinion @tool callables bound to an EvidenceLedger."""
    resolved_repo = repo_root.expanduser().resolve()
    resolved_output = (output_dir or (resolved_repo / "triage_output")).expanduser().resolve()

    @tool(
        name="inspect_git_history",
        description=(
            "Inspect local Git branch, HEAD commit, recent commit subjects, dirty files, "
            "and workspace risk flags in read-only mode."
        ),
        min_scope="READ_ONLY",
        idempotent=True,
    )
    def inspect_git_history(
        repo_path: str = ".",
        max_commits: int = 10,
    ) -> dict[str, Any]:
        target = resolved_repo if repo_path.strip() in {"", "."} else _resolve_within(resolved_repo, repo_path)
        summary = analyze_git_repo(target, max_commits=max_commits)
        payload = summary.model_dump(mode="json")
        entry = ledger.record(
            tool_name="inspect_git_history",
            arguments={"repo_path": str(target), "max_commits": max_commits},
            payload=payload,
        )
        return {"ok": True, "evidence_id": entry.evidence_id, "data": payload}

    @tool(
        name="triage_ci_log",
        description=(
            "Parse a CI, pytest, build, or OpenMinion provider log file into structured "
            "failure signatures and sanitized secret-leak warnings."
        ),
        min_scope="READ_ONLY",
        idempotent=True,
    )
    def triage_ci_log(log_path: str = "ci.log") -> dict[str, Any]:
        candidate = (
            default_ci_log.expanduser().resolve()
            if default_ci_log is not None and log_path.strip() in {"", "ci.log"}
            else _resolve_within(resolved_repo, log_path)
        )
        if not candidate.exists() or not candidate.is_file():
            payload = {
                "log_path": str(candidate),
                "exists": False,
                "findings": [],
                "exposure_alerts": [],
                "note": "CI log file not found.",
            }
        else:
            raw_text = candidate.read_text(encoding="utf-8", errors="replace")
            findings, leaks = analyze_ci_log(raw_text, log_location=candidate.name)
            payload = {
                "log_path": str(candidate),
                "exists": True,
                "findings": [item.model_dump(mode="json") for item in findings],
                "exposure_alerts": [item.model_dump(mode="json") for item in leaks],
            }
        entry = ledger.record(
            tool_name="triage_ci_log",
            arguments={"log_path": str(candidate)},
            payload=payload,
        )
        return {"ok": True, "evidence_id": entry.evidence_id, "data": payload}

    @tool(
        name="verify_runbook_commands",
        description=(
            "Verify shell commands and environment variables in README.md or a Markdown runbook "
            "against actual repository files and .env.example."
        ),
        min_scope="READ_ONLY",
        idempotent=True,
    )
    def verify_runbook_commands(
        repo_path: str = ".",
        doc_file: str = "README.md",
    ) -> dict[str, Any]:
        target = resolved_repo if repo_path.strip() in {"", "."} else _resolve_within(resolved_repo, repo_path)
        result = verify_runbook_markdown(target, doc_file=doc_file)
        payload = result.model_dump(mode="json")
        entry = ledger.record(
            tool_name="verify_runbook_commands",
            arguments={"repo_path": str(target), "doc_file": doc_file},
            payload=payload,
        )
        return {"ok": True, "evidence_id": entry.evidence_id, "data": payload}

    @tool(
        name="probe_openminion_config",
        description=(
            "Inspect an OpenMinion agents.json configuration for provider readiness, "
            "Cortensor timeout floors, and common configuration traps."
        ),
        min_scope="READ_ONLY",
        idempotent=True,
    )
    def probe_openminion_config(config_path: str = ".openminion/agents.json") -> dict[str, Any]:
        repo_candidate = _resolve_within(resolved_repo, config_path)
        if repo_candidate.exists() and repo_candidate.is_file():
            target = repo_candidate
        elif (
            default_config_path is not None
            and config_path.strip() in {"", ".openminion/agents.json"}
        ):
            target = default_config_path.expanduser().resolve()
        else:
            target = repo_candidate
        finding = inspect_openminion_config(target)
        payload = finding.model_dump(mode="json")
        entry = ledger.record(
            tool_name="probe_openminion_config",
            arguments={"config_path": str(target)},
            payload=payload,
        )
        return {"ok": True, "evidence_id": entry.evidence_id, "data": payload}

    @tool(
        name="verify_ledger_claims",
        description=(
            "Audit recorded EvidenceLedger items so the verifier subagent can confirm "
            "every finding and evidence_id before report approval."
        ),
        min_scope="READ_ONLY",
        idempotent=True,
    )
    def verify_ledger_claims(focus: str = "all") -> dict[str, Any]:
        summary = ledger.summary_payload()
        return {
            "ok": True,
            "data": {
                "focus": focus,
                "evidence_count": summary["count"],
                "evidence_ids": [e["evidence_id"] for e in summary["entries"]],
                "entries": summary["entries"],
            },
        }

    @tool(
        name="write_remediation_report",
        description=(
            "Write verified remediation_report.md and triage_summary.json into the approved "
            "output directory. Requires operator approval."
        ),
        dangerous=True,
    )
    def write_remediation_report(
        report_filename: str = "remediation_report.md",
        markdown_content: str = "",
        json_summary: str = "{}",
    ) -> dict[str, Any]:
        safe_name = Path(report_filename.strip() or "remediation_report.md").name
        if not safe_name.endswith(".md"):
            safe_name = f"{safe_name}.md"
        resolved_output.mkdir(parents=True, exist_ok=True)
        md_path = _resolve_within(resolved_output, safe_name)
        json_path = _resolve_within(resolved_output, "triage_summary.json")

        try:
            parsed_json = json.loads(json_summary) if json_summary.strip() else {}
        except json.JSONDecodeError:
            parsed_json = {"raw_summary": json_summary}

        md_path.write_text(markdown_content, encoding="utf-8")
        json_path.write_text(
            json.dumps(parsed_json, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        return {
            "ok": True,
            "data": {
                "markdown_path": str(md_path),
                "json_path": str(json_path),
                "bytes_written": len(markdown_content.encode("utf-8")),
            },
        }

    return SentinelToolkit(
        inspect_git_history=inspect_git_history,
        triage_ci_log=triage_ci_log,
        verify_runbook_commands=verify_runbook_commands,
        probe_openminion_config=probe_openminion_config,
        verify_ledger_claims=verify_ledger_claims,
        write_remediation_report=write_remediation_report,
    )
