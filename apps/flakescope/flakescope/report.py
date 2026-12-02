"""Render a probe as Markdown. Counts and run numbers always come from the probe
data; the reviewer agent contributes the verdict, explanations and next steps."""

from __future__ import annotations

from typing import Any, Callable


def render(
    target: str,
    summary: dict[str, Any],
    trials: list[Any],
    report: Any,
    note: str,
    lookup: Callable[[str], dict[str, str]],
) -> str:
    runs = summary["runs"]
    lines = [f"# FlakeScope report: {target}", ""]
    if report is not None:
        lines += [f"**Verdict: {report.verdict}** — {report.headline}", ""]
    elif note:
        lines += [f"_{note}_", ""]
    lines += [
        f"- Runs: {runs}, median {summary['median_seconds']} s",
        f"- User-visible failures: {summary['user_visible_failures']}/{runs}"
        + (f" (runs {summary['failed_runs']})" if summary["failed_runs"] else ""),
        f"- Runs with internal symptoms: {summary['runs_with_internal_symptoms']}/{runs}",
        "",
        "## Symptoms",
        "",
        "| Symptom | Runs | Known issue |",
        "|---|---|---|",
    ]
    for symptom, data in summary["clusters"].items():
        issue = lookup(symptom)["issue"]
        link = f"[{issue.rsplit('/', 1)[-1]}]({issue})" if issue else "—"
        lines.append(f"| `{symptom}` | {data['count']}/{runs} {data['runs']} | {link} |")
    if not summary["clusters"]:
        lines.append("| none | | |")
    if report is not None and report.findings:
        lines += ["", "## Reviewer findings", ""]
        for finding in report.findings:
            observed = summary["clusters"].get(finding.symptom)
            where = f"runs {observed['runs']}" if observed else "not observed in probe data"
            lines += [
                f"### `{finding.symptom}` ({where})",
                "",
                finding.explanation,
                "",
                f"Next step: {finding.next_step}",
                "",
            ]
        if report.next_steps:
            lines += ["## Next steps", ""] + [f"- {step}" for step in report.next_steps]
    lines += ["", "## Runs", "", "| Run | Exit | Seconds | Symptoms | Reply |", "|---|---|---|---|---|"]
    for trial in trials:
        reply = trial.reply.replace("\n", " ").replace("|", "/")[:90]
        symptoms = ", ".join(trial.symptoms) or "—"
        lines.append(f"| {trial.index} | {trial.exit_code} | {trial.seconds} | {symptoms} | {reply} |")
    return "\n".join(lines) + "\n"
