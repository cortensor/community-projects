"""Closure-ready evidence for one issue, written the way release verifications are reported on the tracker."""
from __future__ import annotations

import os

from .models import IssueCase, ProbeRun, Verdict

REPO_URL = os.environ.get("TALLYMAN_EVIDENCE_URL", "https://github.com/RaYYeR220/tallyman/blob/main/results")
HEADLINE = {
    "ACCEPTED": "PASS",
    "REJECTED": "FAIL — the published fix does not satisfy every acceptance item",
    "VACUOUS": "INCONCLUSIVE — the probe does not reproduce the original defect",
    "NOT_VERIFIABLE_HERE": "NOT VERIFIABLE HERE",
    "NOT_SHIPPED": "NOT SHIPPED",
    "PROBE_ERROR": "PROBE ERROR",
}


def _cell(run: ProbeRun | None, check_id: str) -> str:
    if run is None:
        return "—"
    c = run.check(check_id)
    if c is None:
        return "not run" if not run.crashed else "crashed"
    return "PASS" if c.passed else "FAIL"


def _env_line(run: ProbeRun) -> str:
    sha = f", official PyPI wheel SHA256 `{run.wheel_sha256}`" if run.wheel_sha256 else ""
    py = f", Python {run.python}" if run.python else ""
    files = (f"; all {run.record_files} installed files match the wheel RECORD"
             if run.record_files and run.record_ok == run.record_files else
             f"; {run.record_ok}/{run.record_files} installed files match the wheel RECORD" if run.record_files else "")
    return f"`openminion=={run.version}`{sha}{py}, {run.platform}{files}"


def _short_path(p: str) -> str:
    parts = p.replace("\\", "/").split("/")
    return "/".join(parts[-4:]) if len(parts) > 4 else p


def comment_markdown(v: Verdict, case: IssueCase) -> str:
    lines = [f"**Published-release acceptance for #{case.number}: {case.r_fix or 'no release'} — {HEADLINE[v.verdict]}**", ""]
    if v.verdict == "NOT_SHIPPED":
        lines.append(f"- {v.reasons[0]}")
        return "\n".join(lines)
    fixes = ", ".join(f"#{m.number} (`{m.merge_sha[:9]}`, first released in {m.first_release})" for m in case.merged_prs)
    lines += [f"- Fix: {fixes}"]
    if v.fix:
        lines.append(f"- Fixed release: {_env_line(v.fix)}")
        if v.fix.import_path:
            lines.append(f"- Imports resolved to the clean installation (`{_short_path(v.fix.import_path)}`); "
                         "no checkout was on the path")
    if v.linux_fix:
        lines.append(f"- Same release on Linux: {_env_line(v.linux_fix)} — "
                     f"{sum(c.passed for c in v.linux_fix.checks)}/{len(v.linux_fix.checks)} checks pass")
    if v.prev:
        lines.append(f"- Negative control: the same probe on published {_env_line(v.prev)}")
    lines += ["", f"| check | acceptance item | {case.r_prev or '—'} | {case.r_fix} |", "|---|---|---|---|"]
    for c in (v.fix.checks if v.fix else []):
        mark = " (defect)" if c.bug_specific else ""
        scope = "" if c.scope == "here" else f" _[{c.scope}]_"
        lines.append(f"| `{c.id}`{mark} | {c.claim}{scope} | {_cell(v.prev, c.id)} | {_cell(v.fix, c.id)} |")
    lines += ["", "**Why:** " + " ".join(f"{r}." if not r.endswith(".") else r for r in v.reasons[:4])]
    scopes = {c.scope for c in (v.fix.checks if v.fix else [])}
    notes = []
    if "provider-scripted" in scopes:
        notes.append("model-backed checks use a scripted OpenAI-compatible endpoint on 127.0.0.1, not a live provider")
    if "env-missing" in scopes:
        notes.append("items marked env-missing were not exercised")
    notes.append("each release ran in a fresh virtual environment with an empty home and no credentials")
    lines += ["", "Scope: " + "; ".join(notes) + "."]
    if v.probe_sha256:
        lines.append(f"Probe: [{case.number}/probe.py]({REPO_URL}/{case.number}/probe.py) (sha256 `{v.probe_sha256[:16]}…`), "
                     f"reproducible with `tallyman replay {case.number}`.")
    return "\n".join(lines)
