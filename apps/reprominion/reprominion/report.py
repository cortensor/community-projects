"""Artifact writers: repro.py, verdict.json, REPORT.md, per-attempt records."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .models import ReproPlan, RunResult, Verdict, VerdictReport

FENCE = "````"


def _clip(text: str, limit: int) -> str:
    text = (text or "").rstrip()
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n...[clipped {len(text) - limit} chars]..."


def _section_or_dash(value: Any, fallback: str = "_not recorded_") -> str:
    if value is None or value == "" or value == []:
        return fallback
    return str(value)


def write_outputs(
    out_dir: Path,
    report: VerdictReport,
    issue: dict[str, Any] | None,
    plan: ReproPlan | None,
    run: RunResult | None,
) -> None:
    """Write the four canonical artifacts into ``out_dir``."""

    out_dir.mkdir(parents=True, exist_ok=True)
    if plan is not None:
        (out_dir / "repro.py").write_text(plan.script, encoding="utf-8")
    else:
        (out_dir / "repro.py").write_text(
            "# ReproMinion: no valid ReproPlan was produced for this issue.\n",
            encoding="utf-8",
        )
    (out_dir / "verdict.json").write_text(
        json.dumps(report.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (out_dir / "REPORT.md").write_text(
        render_report(report, issue, plan, run), encoding="utf-8"
    )


def write_attempt_artifact(out_dir: Path, attempt: int, payload: dict[str, Any]) -> Path:
    target_dir = out_dir / "attempts"
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / f"attempt-{attempt}.json"
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def render_report(
    report: VerdictReport,
    issue: dict[str, Any] | None,
    plan: ReproPlan | None,
    run: RunResult | None,
) -> str:
    issue = issue or {}
    lines: list[str] = []
    a = lines.append
    a(f"# ReproMinion report — {report.repo}#{report.issue_number}")
    a("")
    a(f"## Verdict: **{report.verdict.value}**")
    a("")
    a(f"- Reason: {report.reason}")
    a(f"- Attempts: {report.attempts} of {report.max_attempts}")
    a(f"- Pinned package: `{report.package}=={report.version}`")
    a(
        f"- Last run: exit code `{report.exit_code}`, timed out `{report.timed_out}`, "
        f"duration `{report.run_duration_s}s`"
    )
    a(f"- Generated: {report.generated_at} (UTC)")
    a("")

    a("## Issue")
    a("")
    a(f"- Title: {issue.get('title') or report.issue_title or '_unknown_'}")
    a(f"- URL: {issue.get('url') or report.issue}")
    a(f"- State: {issue.get('state') or '_unknown_'} | Labels: {', '.join(issue.get('labels') or []) or 'none'}")
    a("")

    a("## Reproduction plan")
    a("")
    if plan is None:
        a("_No valid ReproPlan was produced._")
        a("")
    else:
        a(f"- Bug summary: {plan.bug_summary}")
        a(f"- Hypothesis: {plan.hypothesis or '_not stated_'}")
        a(f"- Expected behaviour being asserted: {plan.expectation}")
        criteria = ", ".join(
            f"`{c.kind}`" + (f" `{c.value}`" if c.value else "") for c in plan.criteria
        )
        a(f"- Deterministic criteria: {criteria}")
        a(f"- Model-proposed pin: `{plan.package}=={plan.version}`")
        if plan.risk_notes:
            a(f"- Risk notes: {plan.risk_notes}")
        a("")
        a("### Script run (`repro.py`)")
        a("")
        a(f"{FENCE}python")
        a(plan.script.rstrip())
        a(FENCE)
        a("")

    a("## Evidence")
    a("")
    if report.criterion_results:
        a("| criterion | value | passed | detail |")
        a("|---|---|---|---|")
        for result in report.criterion_results:
            value = f"`{result.value}`" if result.value else "—"
            a(f"| `{result.kind}` | {value} | {result.passed} | {result.detail} |")
        a("")
    if run is not None:
        a(f"- Command: sandbox python on `repro.py` (cwd inside `out/_sandboxes/`)")
        a(f"- Exit code: `{run.exit_code}` | timed out: `{run.timed_out}` | duration: `{run.duration_s}s`")
        a(f"- Script SHA-256: `{run.script_sha256}`")
        a("")
        a("**stdout**")
        a("")
        a(f"{FENCE}text")
        a(_clip(run.stdout, 3000) or "(empty)")
        a(FENCE)
        a("")
        a("**stderr**")
        a("")
        a(f"{FENCE}text")
        a(_clip(run.stderr, 3000) or "(empty)")
        a(FENCE)
        a("")
    else:
        a("_No sandbox execution was performed (verdict was decided before running)._")
        a("")

    det = report.determinism
    a("## Determinism check")
    a("")
    if det is None:
        a("_Not run (only REPRODUCED verdicts are re-run)._")
    else:
        a(f"- Runs: {det.runs}")
        a(f"- Identical outcome: {det.identical}")
        a(f"- Second run exit code: {det.second_exit_code} (timed out: {det.second_timed_out})")
        a(f"- Detail: {det.detail or '_none_'}")
    a("")

    a("## Attempts")
    a("")
    if report.attempts_detail:
        a("| attempt | verdict | exit | duration | notes |")
        a("|---|---|---|---|---|")
        for item in report.attempts_detail:
            note = str(item.get("note") or item.get("reason") or "")[:120].replace("|", "/")
            a(
                f"| {item.get('attempt')} | {item.get('verdict')} | "
                f"{item.get('exit_code')} | {item.get('duration_s')} | {note} |"
            )
    else:
        a("_No attempts recorded._")
    a("")

    a("## OpenMinion SDK building blocks used")
    a("")
    extras = report.extras or {}
    blocks = extras.get("sdk_usage") or []
    if blocks:
        a("| block | how it was used here |")
        a("|---|---|")
        for item in blocks:
            a(f"| {item.get('block')} | {item.get('evidence')} |")
    else:
        a("_Not recorded._")
    a("")

    a("## Environment")
    a("")
    model = report.model or {}
    a(f"- OpenMinion SDK version: `{model.get('sdk_version', 'unknown')}`")
    a(f"- Provider: `{model.get('provider', 'unknown')}` ({model.get('provider_host', '')})")
    a(f"- Primary model: `{model.get('primary_model', 'unknown')}`")
    a(f"- Fallback model configured: `{model.get('fallback_model') or 'none'}`")
    a(f"- Sandbox Python: `{report.sandbox_python or 'n/a'}`")
    a(f"- Sandbox env cache reused: `{report.env_cached}`")
    a(f"- Model prompt/plan latency: `{report.timing.get('total_s', 'n/a')}s` total")
    a("")

    if report.notes:
        a("## Notes")
        a("")
        for note in report.notes:
            a(f"- {note}")
        a("")

    if report.degraded:
        a("## Degraded steps")
        a("")
        for note in report.degraded:
            a(f"- {note}")
        a("")

    a("## Honest limits")
    a("")
    a("- The sandbox is isolation-lite: a per-version venv, a fresh working directory, a scrubbed environment and a timeout. The static script guard is a best-effort review aid, not a security boundary.")
    a("- The verdict is only as good as the model-authored script and its assertions; ReproMinion reports the evidence (stdout/stderr, exit code, criterion table) so a human can check it.")
    a("- A REPRODUCED verdict means the issue's expected behaviour was violated on the pinned version in this environment; it does not prove the maintainers' intended fix or the bug's root cause.")
    a("- Publishing is approval-gated and dry-run by default; this report never implies a comment was posted.")
    a("")
    return "\n".join(lines) + "\n"


def verdict_text(report: VerdictReport) -> str:
    symbol = {
        Verdict.REPRODUCED: "REPRODUCED",
        Verdict.NOT_REPRODUCED: "NOT_REPRODUCED",
        Verdict.INCONCLUSIVE: "INCONCLUSIVE",
    }[report.verdict]
    return f"{report.repo}#{report.issue_number}: {symbol} — {report.reason}"


def print_summary(report: VerdictReport) -> None:
    print(verdict_text(report))
