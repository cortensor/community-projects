"""Write report.md and report.json."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .checks import CheckFile
from .diagnose import DiagnosisOutcome, pending_confirmation
from .redact import Redactor
from .runner import StepResult


def _assertion_rows(r: StepResult) -> list[dict]:
    return [
        {"kind": kind, "description": a.description, "ok": a.ok, "observed": a.observed, "why": a.why}
        for kind, a in r.assertions
    ]


_CONFIRM_FIELD = re.compile(r"^\s*(Risk|Reason):\s*(\S.*?)\s*$", re.M)


def exposed_tools(r: StepResult) -> int | None:
    """Most tools the model was offered in an entry LLM call, or None when telemetry does not say."""
    seen = [ev.get("exposed_tool_count", ev.get("tool_schema_count")) for ev in r.key_events
            if ev.get("event") == "llm.call.completed" and ev.get("purpose", "entry") == "entry"]
    seen = [n for n in seen if isinstance(n, int)]
    return max(seen) if seen else None


def policy_block(r: StepResult) -> dict | None:
    """The step stopped at an action-policy confirmation: a prompt in stdout or policy.applied REQUIRE_CONFIRMATION."""
    found = pending_confirmation(r.stdout)
    in_telemetry = any(ev.get("event") == "policy.applied" and str(ev.get("outcome", "")).upper() == "REQUIRE_CONFIRMATION"
                       for ev in r.key_events)
    if not found and not in_telemetry:
        return None
    fields = dict(_CONFIRM_FIELD.findall(r.stdout or "")) if found else {}
    return {"tool": found[0] if found else "", "risk": fields.get("Risk", ""), "reason": fields.get("Reason", ""),
            "source": "stdout and telemetry" if found and in_telemetry else ("stdout" if found else "telemetry")}


def triage_for(r: StepResult, checks: CheckFile) -> dict | None:
    """Why a failing step failed, as far as the check file knows without a model."""
    def entry(k):
        return {"ref": k.ref, "title": k.title, "url": k.url, "status": k.status, "fixed_in": k.fixed_in}

    if r.status == "pass":
        if r.fixed_confirmed:
            return {"kind": "fixed", "refs": [entry(checks.known[x]) for x in r.fixed_confirmed], "note": ""}
        return None
    exposed = exposed_tools(r)
    block = policy_block(r)
    if block and exposed != 0:
        # the model saw the tool and called it; the action policy held the call for a human
        what = block["tool"] or "a tool call"
        detail = ", ".join(f"{k} {block[k]}" for k in ("risk", "reason") if block[k])
        not_refs = [x for x in r.regressions + r.known_refs if checks.known[x].symptom == "tool_hidden"]
        note = (f"{what} stopped at an action-policy confirmation" + (f" ({detail})" if detail else "")
                + (f"; the tool was exposed to the model (exposed_tool_count={exposed})" if exposed else "")
                + (f", so this is not {', '.join(not_refs)}" if not_refs else ""))
        return {"kind": "policy-confirmation", "refs": [], "note": note, "policy": block}
    # a "tool hidden" issue cannot explain a step whose tools were offered to the model
    hidden_only = {x for x in r.regressions if checks.known[x].symptom == "tool_hidden" and exposed}
    regressions = [x for x in r.regressions if x not in hidden_only]
    if regressions:
        return {"kind": "regression", "refs": [entry(checks.known[x]) for x in regressions],
                "note": "this problem was reported as fixed in the installed version and fails again"}
    if hidden_only and not r.known_refs:
        return {"kind": "unexplained", "refs": [],
                "note": f"not {', '.join(sorted(hidden_only))}: the tool was exposed to the model "
                        f"(exposed_tool_count={exposed})"}
    refs = [entry(k) for k in (checks.known[x] for x in r.known_refs)]
    if refs and r.unexplained == 0:
        return {"kind": "known", "refs": refs, "note": ""}
    if r.step.model_dependent:
        return {"kind": "model-dependent", "refs": refs, "note": r.step.model_dependent}
    if refs:
        return {"kind": "partly-known", "refs": refs, "note": f"{r.unexplained} failed assertion(s) are not explained by a known issue"}
    if r.fixed_confirmed:
        # the assertion that tracked the old problem passes; something else fails now
        return {"kind": "unexplained", "refs": [], "fixed": [entry(checks.known[x]) for x in r.fixed_confirmed],
                "note": "the old problem is fixed here, the failing assertion is a different one"}
    return {"kind": "unexplained", "refs": [], "note": ""}


def triage_label(t: dict | None) -> str:
    if not t:
        return "-"
    refs = ", ".join(x["ref"] for x in t["refs"])
    if t["kind"] == "unexplained" and t.get("fixed"):
        fx = t["fixed"]
        return f"unexplained (fixed in {fx[0].get('fixed_in')}: {', '.join(x['ref'] for x in fx)})"
    if t["kind"] == "policy-confirmation":
        p = t.get("policy") or {}
        return "policy confirmation" + (f": {p['tool']}" if p.get("tool") else "") + (
            f" (Risk: {p['risk']})" if p.get("risk") else "")
    fixed_in = next((x["fixed_in"] for x in t["refs"] if x.get("fixed_in")), "")
    return {"fixed": f"fixed in {fixed_in}: {refs}", "regression": f"REGRESSION: {refs} (fixed in {fixed_in})",
            "known": f"known: {refs}", "model-dependent": "model-dependent" + (f" (see {refs})" if refs else ""),
            "partly-known": f"partly known: {refs}", "unexplained": "unexplained"}[t["kind"]]


def build_report(
    checks: CheckFile,
    results: list[StepResult],
    *,
    env: dict[str, str],
    outcomes: dict[str, DiagnosisOutcome],
    diag_info: dict[str, Any] | None,
    upstream_history: list[dict],
    no_model: bool,
    redact: Redactor,
    started_at: datetime | None = None,
) -> dict:
    steps = []
    for r in results:
        o = outcomes.get(r.step.id)
        steps.append({
            "id": r.step.id,
            "title": r.step.title,
            "status": r.status,
            "command": r.command_line,
            "exit_code": r.exit_code,
            "timed_out": r.timed_out,
            "duration_s": r.duration_s,
            "error": r.error,
            "triage": triage_for(r, checks),
            "assertions": _assertion_rows(r),
            "stdout_tail": r.stdout.strip()[-2500:],
            "stderr_tail": r.stderr.strip()[-2500:],
            "telemetry_event_counts": dict(sorted(r.telemetry_summary.items(), key=lambda kv: -kv[1])[:15]),
            "telemetry_key_events": r.key_events[:30],
            "diagnosis": o.diagnosis.model_dump() if o and o.diagnosis else None,
            "diagnosis_meta": None if o is None else {
                "error": o.error,
                "structured_by": o.structured_by,
                "notes": o.notes[-3000:],
                "raw_text": o.raw_text[-1500:],
                "issue_draft": f"issues/{o.draft_file}" if o.draft_file else "",
                "tool_calls": o.tool_calls,
                "llm_calls": o.llm_calls,
                "total_tokens": o.total_tokens,
                "duration_s": o.duration_s,
                "llm_timeline": o.llm_timeline,
            },
        })
    counts = {s: sum(1 for r in results if r.status == s) for s in ("pass", "fail", "error")}
    report = {
        "tool": "smokejack",
        "generated_at": (started_at or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "target": {"name": checks.name, "repo": checks.repo, "check_file": checks.source.name if checks.source else ""},
        "environment": env,
        "mode": "no-model" if no_model else "with-diagnosis",
        "summary": counts,
        "diagnosis_runtime": diag_info or {},
        "upstream_searches": upstream_history,
        "steps": steps,
    }
    return redact.redact_obj(report)


def render_markdown(report: dict) -> str:
    s = report["summary"]
    env = report["environment"]
    lines = [
        f"# Smokejack report: {report['target']['name']}",
        "",
        f"Generated {report['generated_at']}. Mode: {report['mode']}.",
        "",
        "## Environment",
        "",
        *[f"- {k}: {v}" for k, v in env.items() if v],
        "",
        "## Summary",
        "",
        f"{s['pass']} passed, {s['fail']} failed, {s['error']} could not run.",
        "",
        "| Step | Status | Exit | Time | Triage | Failed assertions |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for st in report["steps"]:
        failed = [a["description"] for a in st["assertions"] if not a["ok"]]
        exit_txt = "timeout" if st["timed_out"] else str(st["exit_code"])
        lines.append(
            f"| `{st['id']}` | {st['status'].upper()} | {exit_txt} | {st['duration_s']}s | "
            f"{triage_label(st.get('triage'))} | {'; '.join(failed).replace('|', '/') or '-'} |"
        )
    diag = report.get("diagnosis_runtime")
    if diag:
        wa = diag.get("workaround", {})
        lines += [
            "",
            "## Diagnosis agent",
            "",
            f"- Tool exposure path: `{wa.get('path', 'n/a')}`"
            + (f" (hidden before: {wa['hidden_before']})" if wa.get("hidden_before") else " (the SDK exposed the tools on its own)"),
            f"- Approvals: {len(diag.get('approvals', []))} asked "
            f"({diag.get('approval_callback_fired', 0)} through approval_callback, "
            f"{len(diag.get('approvals', [])) - diag.get('approval_callback_fired', 0)} as a text confirmation reply)"
            + "".join(f"; {a['tool']}: {a['decision']}" for a in diag.get("approvals", [])),
        ]
        if wa.get("note"):
            lines.append(f"- Note: {wa['note']}")
    for st in report["steps"]:
        lines += ["", f"## {st['id']}: {st['status'].upper()}", "", st["title"], "",
                  f"Command: `{' '.join(st['command'])}`", ""]
        lines.append("| Assertion | Result | Observed |")
        lines.append("| --- | --- | --- |")
        for a in st["assertions"]:
            lines.append(f"| {a['description'].replace('|', '/')} | {'ok' if a['ok'] else 'FAILED'} | "
                         f"{a['observed'].replace('|', '/')} |")
        if st["status"] == "pass":
            continue
        t = st.get("triage")
        if t:
            lines += ["", f"Triage: **{triage_label(t)}**" + (f". {t['note']}" if t["note"] else "")]
            for x in t["refs"]:
                lines.append(f"- {x['ref']} {x['title']} ({x['status']}): {x['url']}" if x["status"]
                             else f"- {x['ref']} {x['title']}: {x['url']}")
        lines += ["", "<details><summary>Evidence</summary>", ""]
        if st["error"]:
            lines += [f"Error: {st['error']}", ""]
        if st["stdout_tail"]:
            lines += ["stdout (tail):", "```", st["stdout_tail"], "```"]
        if st["stderr_tail"]:
            lines += ["stderr (tail):", "```", st["stderr_tail"], "```"]
        if st["telemetry_key_events"]:
            lines += ["Telemetry facts:", "```"]
            for ev in st["telemetry_key_events"][:20]:
                lines.append(" ".join(f"{k}={v}" for k, v in ev.items() if k != "output"))
            lines += ["```"]
        lines += ["", "</details>"]
        d, meta = st["diagnosis"], st["diagnosis_meta"]
        if d:
            lines += ["", "### Diagnosis", "", d["summary"], "",
                      f"- Suspected root cause: {d['suspected_root_cause']}",
                      f"- Confidence: {d['confidence']}",
                      f"- Known upstream: {'yes' if d['is_known_upstream'] else 'no'}"]
            if d["upstream_refs"]:
                lines += ["- Upstream: " + ", ".join(d["upstream_refs"])]
            if d["file_refs"]:
                lines += ["- Files: " + ", ".join(f"`{f}`" for f in d["file_refs"])]
            if d["suggested_fix"]:
                lines += [f"- Suggested fix: {d['suggested_fix']}"]
        if meta:
            if meta["error"]:
                lines += ["", f"Diagnosis problem: {meta['error']}"]
                if meta["raw_text"]:
                    lines += ["```", meta["raw_text"], "```"]
            if meta.get("structured_by") == "fallback":
                lines += ["", "The model did not return valid JSON, so the diagnosis above was extracted from its notes "
                          "and is marked low confidence."]
                if meta["raw_text"] and not meta["error"]:
                    lines += ["```", meta["raw_text"], "```"]
            if meta.get("notes"):
                lines += ["", "<details><summary>Investigation notes</summary>", "", meta["notes"].strip(), "", "</details>"]
            used = ", ".join(c["tool"] or "?" for c in meta["tool_calls"]) or "none"
            lines += ["", f"Agent tool calls: {used}. LLM calls: {meta['llm_calls']}, "
                      f"tokens: {meta['total_tokens']}, time: {meta['duration_s']}s."]
            if meta.get("llm_timeline"):
                lines += ["", "Model calls: " + "; ".join(
                    f"{c['purpose']} {c['seconds']}s at {c.get('at')}s" for c in meta["llm_timeline"])]
            if meta["issue_draft"]:
                lines += [f"Issue draft: `{meta['issue_draft']}`"]
    hist = report.get("upstream_searches") or []
    if hist:
        lines += ["", "## Upstream searches", ""]
        for h in hist:
            tag = " (cached)" if h["cached"] else ""
            lines.append(f"- `{h['query']}`{tag}" + (f" ({h['note']})" if h["note"] else ""))
            for r in h["results"][:5]:
                lines.append(f"  - {r['kind']} #{r['number']} [{r['state']}] {r['title']} {r['url']}")
    return "\n".join(lines) + "\n"


def write_report(out_dir: Path, report: dict) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    jpath = out_dir / "report.json"
    mpath = out_dir / "report.md"
    jpath.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    mpath.write_text(render_markdown(report))
    return mpath, jpath
