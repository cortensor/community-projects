"""Markdown report. Facts come from the scan and changelog; the model only fills verdicts."""

from __future__ import annotations

import datetime as dt
from collections import Counter

from .agent import BumpOutcome, Finding
from .releases import Bullet, Candidate
from .scan import ProjectScan

ORDER = ["breaking", "behavior", "unclassified", "none"]


def _short(text: str, n: int = 320) -> str:
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def render(
    scan: ProjectScan,
    old: str,
    new: str,
    between: list[Bullet],
    candidates: list[Candidate],
    findings: list[Finding] | None,
    bump: BumpOutcome | None = None,
    model_label: str = "",
) -> str:
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    pin = scan.pins[0] if scan.pins else None
    out = [
        f"# OpenMinion upgrade report: {old} -> {new}",
        "",
        f"- Project: `{scan.root.name}`",
        f"- Pin: `{pin.path}:{pin.line}` (`openminion{pin.operator}{pin.version}`)" if pin else "- Pin: none found (version given with --from)",
        f"- Changelog entries in range: {len(between)}; entries naming something this project uses: {len(candidates)}",
        f"- OpenMinion usage sites scanned: {len(scan.usages)}",
        f"- Generated: {now}" + (f" with model `{model_label}`" if model_label else ""),
        "",
    ]
    if findings is None:
        out += ["## Candidates (no model run)", ""]
        for c in candidates:
            out.append(f"- **{c.bullet.id}** matches `{'`, `'.join(c.matched)}`: {_short(c.bullet.text)}")
        return "\n".join(out) + "\n"

    counts = Counter(f.severity for f in findings)
    out += ["## Summary", "", "| Severity | Count |", "| --- | --- |"]
    out += [f"| {s} | {counts.get(s, 0)} |" for s in ORDER]
    out.append("")
    for sev in ORDER:
        group = [f for f in findings if f.severity == sev]
        if not group or sev == "none":
            continue
        out += [f"## {sev.capitalize()}", ""]
        for f in group:
            b = f.candidate.bullet
            out.append(f"### {b.id}" + (f" (refs {', '.join('#' + r for r in b.refs)})" if b.refs else ""))
            out.append("")
            out.append(f"> {_short(b.text, 600)}")
            out.append("")
            if f.verdict:
                if f.verdict.affected:
                    out.append("- Affected: " + ", ".join(f"`{a}`" for a in f.verdict.affected))
                if f.verdict.action:
                    out.append(f"- Action: {f.verdict.action}")
                out.append(f"- Why: {f.verdict.reason}")
            if f.reviewed:
                if f.reviewed.reason.startswith("review unavailable"):
                    tag = "unavailable (skeptic turn failed), kept as breaking"
                else:
                    tag = "confirmed" if f.reviewed.confirmed else "not confirmed, downgraded to behavior"
                out.append(f"- Skeptic review: {tag}." + ("" if tag.startswith("unavailable") else f" {f.reviewed.reason}"))
            if f.error:
                out.append(f"- Error: {f.error}")
            out.append("")
    nones = [f for f in findings if f.severity == "none"]
    if nones:
        out += ["## No effect", ""]
        out += [f"- {f.candidate.bullet.id}: {f.verdict.reason if f.verdict else ''}" for f in nones]
        out.append("")
    if bump is not None:
        out += ["## Pin update", ""]
        state = {True: "approved", False: "denied", None: "not requested by the model"}[bump.approved]
        out.append(f"- Approval: {state}")
        out.append(f"- File changed (read back from disk): {'yes' if bump.written else 'no'}")
        out.append(f"- Agent reply: {bump.detail}")
        out.append("")
    out += ["## Run log", "", "| Entry | Severity | Seconds | Tool calls | Failed attempts | Typed by | Session |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for f in findings:
        failed = ", ".join(f.failures) or "-"
        out.append(f"| {f.candidate.bullet.id} | {f.severity} | {f.seconds} | {len(f.tool_calls)} | {failed} | {f.typed_by or '-'} | `{f.session_id}` |")
    return "\n".join(out) + "\n"
