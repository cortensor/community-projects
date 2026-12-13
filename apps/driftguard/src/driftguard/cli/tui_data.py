"""Data loader and shared metadata for DriftGuard CLI and Textual TUI."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from rich.text import Text

from driftguard.diagnostics.secret_redactor import redact_payload
from driftguard.diagnostics.trace_recorder import RunTraceSummary
from driftguard.domain.models import DriftAuditReport

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEMO_FIXTURE_PATH = PROJECT_ROOT / "fixtures" / "sample_drifted_repo"

BUILDING_BLOCKS: list[tuple[str, str]] = [
    ("Agent Execution & Forced Tools", "Agent(..., forced_tools=['scan_markdown_claims'])"),
    ("Models & Provider Switching", "agents.json profile via provider_factory.py (incl. Cortensor Portal)"),
    ("Structured Tools", "@tool(min_scope='READ_ONLY', idempotent=True)"),
    ("Permissions & Human Approval", "approval_callback & policy_confirmation_prompt"),
    ("Durable Sessions & Resume", "session_id, interactive thread_id, & resume=True"),
    ("Portable Memory", "openminion.modules.memory.portability.MemoryBundle"),
    ("Skills / Prompt Pack", "skills/drift-auditor/SKILL.md"),
    ("Bounded Delegation", "subagent(parent, name='evidence-verifier') & Handoff(target=...)"),
    ("Typed Structured Output", "output_type=DriftAuditReport & AgentOutputValidationError"),
    ("Diagnostics & Telemetry", "AgentRunResult.stats & agent.run_stream(..., on_delta=...)"),
]

KIND_LABELS = {
    "repo_path": "Missing File",
    "cli_command": "Broken Command",
    "python_import": "Removed Code",
}


def format_diff_renderable(unified_diff: str, max_lines: int = 16) -> Text:
    """Render a line-numbered unified diff with subtle soft-green / soft-red tones."""
    text = Text()
    lines = unified_diff.splitlines()[:max_lines]
    for idx, line in enumerate(lines, start=1):
        num = f"{idx:2d} "
        text.append(num, style="#5C6373")
        if line.startswith("+") and not line.startswith("+++"):
            text.append(line + "\n", style="#4ADE80 on #132D21")
        elif line.startswith("-") and not line.startswith("---"):
            text.append(line + "\n", style="#F87171 on #32161A")
        elif line.startswith(("@@", "---", "+++")):
            text.append(line + "\n", style="bold #8E95A5")
        else:
            text.append(line + "\n", style="#C4C9D4")
    return text


def has_live_api_key() -> bool:
    """Return True when any supported LLM API key is configured in environment."""
    keys = (
        "OPENAI_API_KEY",
        "GEMINI_API_KEY",
        "ANTHROPIC_API_KEY",
        "OPENROUTER_API_KEY",
        "GROQ_API_KEY",
        "CORTENSOR_API_KEY",
        "CORTENSOR_PORTAL_API_KEY",
    )
    return any(bool(os.environ.get(k, "").strip()) for k in keys)


def _read_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def collect_diffs(patch_dirs: list[Path]) -> list[dict[str, str]]:
    """Load unified .diff preview files cleanly."""
    diffs: list[dict[str, str]] = []
    seen: set[str] = set()
    for directory in patch_dirs:
        if not directory.is_dir():
            continue
        for diff_file in sorted(directory.glob("*.diff")):
            if diff_file.name in seen:
                continue
            seen.add(diff_file.name)
            diffs.append(
                {
                    "file": diff_file.name,
                    "content": diff_file.read_text(encoding="utf-8", errors="replace"),
                }
            )
    return diffs


def run_models_to_dict(
    run_id: str,
    label: str,
    report: DriftAuditReport,
    trace: RunTraceSummary,
    patch_dirs: list[Path] | None = None,
) -> dict[str, Any]:
    """Convert typed Pydantic report & trace into a redacted TUI run payload."""
    diffs = collect_diffs(patch_dirs or [])
    if not diffs and report.patches:
        diffs = [
            {"file": p.target_file, "content": p.unified_diff}
            for p in report.patches
            if p.unified_diff
        ]
    return redact_payload(
        {
            "id": run_id,
            "label": label,
            "report": report.model_dump(mode="json"),
            "trace": trace.model_dump(mode="json"),
            "diffs": diffs,
        }
    )


def load_initial_runs(project_root: Path | None = None) -> list[dict[str, Any]]:
    """Load saved redacted demo & dogfood runs for instant TUI display."""
    root = (project_root or PROJECT_ROOT).resolve()
    dg = root / ".driftguard"
    candidates = [
        (
            "demo",
            "Demo Project",
            dg / "user_demo_live",
            [dg / "cli_modern_demo", dg / "cli_demo_offline"],
        ),
        (
            "dogfood",
            "OpenMinion Repo",
            dg / "openminion_dogfood_v4",
            [],
        ),
    ]
    runs: list[dict[str, Any]] = []
    for run_id, label, artifact_dir, patch_dirs in candidates:
        report = _read_json(artifact_dir / "audit-report.json")
        trace = _read_json(artifact_dir / "trace-metrics.json")
        if report and trace:
            runs.append(
                redact_payload(
                    {
                        "id": run_id,
                        "label": label,
                        "report": report,
                        "trace": trace,
                        "diffs": collect_diffs(patch_dirs),
                    }
                )
            )
    return runs
