"""Before/after table for two Smokejack reports (``smokejack compare``)."""

from __future__ import annotations

import json
from pathlib import Path


class CompareError(Exception):
    pass


def load_report(path: str | Path) -> dict:
    p = Path(path)
    try:
        data = json.loads(p.read_text())
    except FileNotFoundError as exc:
        raise CompareError(f"report not found: {p}") from exc
    except json.JSONDecodeError as exc:
        raise CompareError(f"{p.name} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict) or data.get("tool") != "smokejack" or not isinstance(data.get("steps"), list):
        raise CompareError(f"{p.name} is not a Smokejack report.json")
    return data


def _refs(step: dict | None) -> list[str]:
    if not step:
        return []
    t = (step.get("triage") or {})
    return [x["ref"] for x in t.get("refs", []) + t.get("fixed", [])]


def _kind(step: dict | None) -> str:
    return ((step or {}).get("triage") or {}).get("kind", "")


def _note(old: dict | None, new: dict | None) -> str:
    if old is None:
        return "new step"
    if new is None:
        return "step no longer in the check file"
    o, n = old["status"], new["status"]
    t = new.get("triage") or {}
    if o != "pass" and n == "pass":
        fixed_in = next((x.get("fixed_in") for x in t.get("refs", []) if x.get("fixed_in")), "")
        return f"fixed in {fixed_in}" if t.get("kind") == "fixed" and fixed_in else "fixed"
    if o == "pass" and n != "pass":
        return "regression"
    if n == "pass":
        return "unchanged"
    kind = t.get("kind")
    if kind == "regression":
        return "regression: reported as fixed, fails again"
    if kind == "known":
        return "still failing, known upstream"
    if kind == "policy-confirmation":
        return "stopped at a policy confirmation"
    if kind == "model-dependent":
        return "still failing, depends on the model"
    if t.get("fixed"):
        return "old problem fixed, now fails for another reason"
    return "still failing, not explained"


def compare_reports(old: dict, new: dict) -> list[dict]:
    old_steps = {s["id"]: s for s in old["steps"]}
    new_steps = {s["id"]: s for s in new["steps"]}
    order = [s["id"] for s in new["steps"]] + [i for i in old_steps if i not in new_steps]
    rows = []
    for sid in order:
        o, n = old_steps.get(sid), new_steps.get(sid)
        # the new report names the issue that explains the step now; fall back to the old one
        issues = list(dict.fromkeys(_refs(n) or _refs(o)))
        rows.append({
            "step": sid,
            "old": o["status"] if o else "-",
            "new": n["status"] if n else "-",
            "issues": issues,
            "note": _note(o, n),
        })
    return rows


def render_markdown(old: dict, new: dict) -> str:
    rows = compare_reports(old, new)
    ov, nv = old["environment"].get("openminion", "?"), new["environment"].get("openminion", "?")
    counts = {
        "fixed": sum(1 for r in rows if r["note"].startswith("fixed")),
        "regressed": sum(1 for r in rows if r["note"].startswith("regression")),
        "unchanged": sum(1 for r in rows if r["new"] == r["old"] and not r["note"].startswith("regression")),
    }
    lines = [
        f"# Smokejack compare: openminion {ov} to {nv}",
        "",
        f"Old report generated {old.get('generated_at', '?')}, new report generated {new.get('generated_at', '?')}.",
        f"Model: {new['environment'].get('provider') or 'n/a'}.",
        "",
        "| Step | Old | New | Issue | Note |",
        "| --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        lines.append(f"| `{r['step']}` | {r['old'].upper()} | {r['new'].upper()} | "
                     f"{', '.join(r['issues']) or '-'} | {r['note']} |")
    old_p, new_p = old["summary"], new["summary"]
    lines += [
        "",
        f"Old: {old_p['pass']} passed, {old_p['fail']} failed, {old_p['error']} could not run. "
        f"New: {new_p['pass']} passed, {new_p['fail']} failed, {new_p['error']} could not run.",
        f"{counts['fixed']} step(s) fixed, {counts['regressed']} regressed, {counts['unchanged']} with the same status.",
        "",
    ]
    return "\n".join(lines)
