"""Terminal, Markdown, and JSON reports, incl. cross-provider matrix."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .cases import Suite
from .runner import CaseResult


def _status(r: CaseResult) -> str:
    if r.error:
        return "ERROR"
    return "PASS" if r.passed else "FAIL"


def render_terminal(suite: Suite, results: list[CaseResult]) -> str:
    lines = [f"MinionQA suite: {suite.name} ({suite.source})", ""]
    for r in results:
        lines.append(
            f"[{_status(r)}] {r.case_id} @ {r.provider} ({r.elapsed_s:.1f}s)"
        )
        if r.error:
            lines.append(f"    error: {r.error}")
        elif r.verdict:
            for check in r.verdict.checks:
                mark = "ok " if check.passed else "BAD"
                lines.append(f"    [{mark}] {check.name}: {check.detail}")
    lines.append("")
    lines.append(render_matrix(suite, results))
    passed = sum(1 for r in results if r.passed)
    lines.append(f"Total: {passed}/{len(results)} passed")
    return "\n".join(lines)


def render_matrix(suite: Suite, results: list[CaseResult]) -> str:
    providers = list(dict.fromkeys(r.provider for r in results))
    by_key = {(r.case_id, r.provider): r for r in results}
    case_ids = list(dict.fromkeys(r.case_id for r in results))
    header = "| case | " + " | ".join(providers) + " |"
    sep = "|---|" + "---|" * len(providers)
    rows = [header, sep]
    for case_id in case_ids:
        cells = []
        for provider in providers:
            r = by_key.get((case_id, provider))
            cells.append(
                f"{_status(r)} ({r.elapsed_s:.0f}s)" if r else "—"
            )
        rows.append(f"| {case_id} | " + " | ".join(cells) + " |")
    return "\n".join(rows)


def render_markdown(suite: Suite, results: list[CaseResult]) -> str:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    passed = sum(1 for r in results if r.passed)
    out = [
        f"# MinionQA report — {suite.name}",
        "",
        f"- Generated: {now}",
        f"- Case file: `{suite.source}`",
        f"- Result: **{passed}/{len(results)} passed**",
        "",
        "## Cross-provider consistency matrix",
        "",
        render_matrix(suite, results),
        "",
        "## Case details",
        "",
    ]
    prompts = {c.id: c.prompt for c in suite.cases}
    for r in results:
        out.append(f"### [{_status(r)}] {r.case_id} @ {r.provider}")
        out.append("")
        out.append(f"- Prompt: {prompts.get(r.case_id, '')}")
        out.append(f"- Elapsed: {r.elapsed_s:.1f}s · session `{r.session_id}`")
        if r.metadata:
            out.append(f"- Run metadata: `{json.dumps(r.metadata, default=str)}`")
        if r.error:
            out.append(f"- Error: `{r.error}`")
        traj = (
            " -> ".join(
                f"{c.tool}({', '.join(f'{k}={v!r}' for k, v in c.args.items())})"
                f" = {c.result!r}"
                for c in r.trajectory
            )
            or "(no tool calls)"
        )
        out.append(f"- Trajectory: {traj}")
        out.append(f"- Answer: {r.answer[:500]!r}")
        if r.verdict:
            out.append("- Checks:")
            for check in r.verdict.checks:
                mark = "✅" if check.passed else "❌"
                out.append(f"  - {mark} `{check.name}` — {check.detail}")
        out.append("")
    return "\n".join(out)


def write_reports(
    suite: Suite, results: list[CaseResult], out_dir: Path
) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    md_path = out_dir / "report.md"
    json_path = out_dir / "report.json"
    md_path.write_text(render_markdown(suite, results), encoding="utf-8")
    payload = {
        "suite": suite.name,
        "source": suite.source,
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "passed": sum(1 for r in results if r.passed),
        "total": len(results),
        "results": [r.to_dict() for r in results],
    }
    json_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )
    return md_path, json_path
