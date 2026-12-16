"""Triage agent: turns one failed probe into a classified, deduplicated finding.

Pipeline (all OpenMinion SDK):
  1. investigator  Agent + read-only tools + the gauntlet-triage SKILL.md procedure
  2. classifier    Agent(output_type=TriageVerdict) turns notes into a typed verdict
  3. reviewer      subagent() of the classifier checks the verdict against evidence
  4. publisher     Agent with save_bug_draft, a write tool gated by human approval
"""

from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Callable, Literal, Optional

from pydantic import BaseModel, Field, ValidationError

from . import known_issues, store
from .redact import redact
from .probes import REGISTRY
from .probes.base import lean_tool
from .targets import ROOT, Target, all_targets, get_target, prepare

SKILL_PATH = ROOT / "skills" / "gauntlet-triage" / "SKILL.md"
DRAFTS = ROOT / "reports" / "drafts"

ApprovalFn = Callable[[str, dict, str], bool]


class TriageVerdict(BaseModel):
    classification: Literal["known_issue", "new_bug", "provider_limit", "flaky", "expected"]
    duplicate_of: Optional[int] = Field(
        default=None, description="Existing issue number when classification is known_issue"
    )
    title: str = Field(description="Issue title, under 100 characters")
    summary: str = Field(description="Two sentences: what breaks and why it matters")
    area: str = Field(description="One of: tools, runtime, approvals, sessions, memory, skills, llm, cli, sdk")
    repro_steps: list[str] = Field(default_factory=list)
    expected: str = ""
    actual: str = ""
    impact: str = ""


CANNED = (
    "could not safely update the task conditions",
    "closure judgment unavailable",
    "couldn't provide a grounded",
    '{"tool_calls":',
)


def _canned(text: str) -> bool:
    """OpenMinion runtime fallbacks that replace the model's answer (#719, #1021, #726)."""
    low = (text or "").lower()
    return any(phrase in low for phrase in CANNED)


def run_paced(agent, message: str, attempts: int = 5, **kwargs):
    """agent.run, waiting out per-minute rate limits; daily limits still raise."""
    from openminion import ProviderError

    for attempt in range(attempts):
        try:
            return agent.run(message, **kwargs)
        except ProviderError as exc:
            text = str(exc)
            per_minute = getattr(exc, "code", "") == "RATE_LIMITED" and "per day" not in text and "(TPD)" not in text
            if not per_minute or attempt == attempts - 1:
                raise
            time.sleep(65)  # one full per-minute window
    raise RuntimeError("unreachable")


def pick_triage_target() -> Target:
    wanted = os.environ.get("GAUNTLET_TRIAGE_TARGET", "").strip()
    if wanted:
        return get_target(wanted)
    order = ["cortensor-portal", "gemini", "groq-qwen", "groq-120b", "groq"]
    ready = {t.id: t for t in all_targets() if t.has_credentials() and t.preset != "echo"}
    for target_id in order:
        if target_id in ready:
            return ready[target_id]
    raise RuntimeError("Triage needs a real model. Add a key to .env (see .env.example).")


def use_target(target: Target) -> str:
    """Point this process's OpenMinion runtime at the target's private home."""
    prepare(target)
    os.environ["OPENMINION_HOME"] = str(target.home)
    os.environ["OPENMINION_DATA_ROOT"] = str(target.data_root)
    return str(target.config_path)


# ----------------------------------------------------------------- tools
def _build_tools(failure: dict):
    from openminion import tool

    @tool(min_scope="READ_ONLY", idempotent=True)
    def get_probe_failure() -> str:
        """Return the failed probe's expectation, actual result, environment and evidence."""
        payload = {
            k: failure.get(k)
            for k in (
                "probe_id", "block", "title", "expect", "status", "detail", "expected",
                "actual", "target", "model", "network", "openminion_version", "latency_ms",
            )
        }
        payload["evidence"] = json.dumps(failure.get("evidence"), default=str)[:900]
        payload["history_on_this_target"] = [
            h["status"] for h in store.probe_history(failure["probe_id"], failure["target"])
        ]
        return json.dumps(payload, default=str)[:2400]

    @tool(min_scope="READ_ONLY", idempotent=True)
    def search_known_issues(query: str) -> str:
        """Search existing OpenMinion GitHub issues. Returns the top matches with number, title and state."""
        hits = known_issues.search(query, limit=5)
        if not hits:
            return "no matching issues"
        lines = [f"#{h['number']} [{h.get('state', '?')}] {h['title']}" for h in hits]
        return "\n".join(lines)[:1600]

    @tool(min_scope="READ_ONLY", idempotent=True)
    def read_sdk_source(symbol: str) -> str:
        """Find a function, class or phrase in the installed OpenMinion source and return nearby lines."""
        return sdk_grep(symbol)

    return [get_probe_failure, search_known_issues, read_sdk_source]


def sdk_grep(symbol: str, max_hits: int = 3, context: int = 10) -> str:
    import openminion

    root = Path(openminion.__file__).parent
    needle = symbol.strip()
    if not needle or len(needle) > 120:
        return "give a short symbol or phrase"
    pattern = re.compile(re.escape(needle))
    hits: list[str] = []
    for path in sorted(root.rglob("*.py")):
        try:
            lines = path.read_text(errors="ignore").splitlines()
        except OSError:
            continue
        for i, line in enumerate(lines):
            if pattern.search(line):
                lo, hi = max(0, i - 2), min(len(lines), i + context)
                rel = path.relative_to(root.parent)
                hits.append(f"# {rel}\n" + "\n".join(lines[lo:hi]))
                break
        if len(hits) >= max_hits:
            break
    return "\n\n".join(hits)[:2400] if hits else f"no source match for {needle!r}"


# --------------------------------------------------------------- pipeline
def triage(
    run_id: str,
    probe_id: str,
    *,
    approval: ApprovalFn | None = None,
    on_step: Callable[[str, str], None] | None = None,
) -> int:
    """Triage one failed result and return the stored finding id."""
    from openminion import subagent, tool

    def step(name: str, text: str) -> None:
        if on_step:
            on_step(name, text)

    failure = store.get_result(run_id, probe_id)
    if not failure:
        raise KeyError(f"no result for {run_id}/{probe_id}")
    if failure["status"] not in ("fail", "error"):
        raise ValueError(f"{probe_id} {failure['status']}ed; only fail/error results are triaged")

    target = pick_triage_target()
    config_path = use_target(target)
    session = f"triage-{run_id[:15]}-{probe_id.replace('.', '-')}-{int(time.time())}"
    skill = SKILL_PATH.read_text()
    spec = REGISTRY.get(probe_id)
    hint = (
        f"The probe author linked these issues as related: {list(spec.related_issues)}. "
        "Confirm the root cause before calling it a duplicate."
        if spec and spec.related_issues
        else ""
    )

    # 1. investigate
    step("investigate", f"Investigating on {target.label} ({target.model})")
    from openminion import Agent

    # Gemini and Gemma tend to fill task_update.question_quote on a fresh request,
    # which OpenMinion rejects with a canned "restate the task" reply (#927, fix PR #978).
    ask_suffix = " Start a new task; this is not an answer to a clarification question."
    # No forced_tools: forcing a tool makes some models trip OpenMinion's task-update
    # check and return a canned "restate the current task" reply (#719).
    ask = (
        "Investigate this failed probe. Call get_probe_failure, then search_known_issues with "
        "two or three phrasings, and read_sdk_source if an SDK symbol is involved. "
        f"{hint} Finish with: classification, duplicate issue number if any, root cause, "
        "and a draft title." + ask_suffix
    )
    notes_text = ""
    for attempt in range(2):
        with Agent(
            config_path=config_path,
            name="gauntlet-investigator",
            instructions=(
                "You triage failures found by Gauntlet, a conformance suite for the OpenMinion SDK. "
                "Follow this skill exactly:\n\n" + skill
            ),
            tools=_build_tools(failure),
            session_id=f"{session}-investigate-{attempt}",
        ) as investigator:
            notes_text = run_paced(investigator, ask, timeout_seconds=300).text
        if not _canned(notes_text):
            break
        step("investigate", f"OpenMinion returned a canned reply ({notes_text[:90]!r}); retrying in a new session")
    if _canned(notes_text):
        notes_text = "Investigator unavailable. Failure record: " + json.dumps(
            {k: failure.get(k) for k in ("probe_id", "expected", "actual", "detail")}, default=str
        )

    class _Notes:
        text = notes_text

    notes = _Notes()
    step("investigate", notes.text[:1200])

    # 2. classify (typed output) + 3. review (subagent)
    step("classify", "Producing a typed verdict")
    verdict: TriageVerdict | None = None
    review_text = ""
    # A typed tool, not output_type: OpenMinion's closure judge rewrites or voids a
    # bare-JSON final answer (#1087, #1050), while tool arguments go through the
    # provider's native tool-call schema. The arguments are validated with the same
    # Pydantic model output_type would use.
    submitted: list[TriageVerdict] = []

    @tool(min_scope="READ_ONLY", idempotent=True)
    def submit_verdict(
        classification: str,
        title: str,
        summary: str,
        area: str,
        repro_steps: list[str],
        impact: str,
        duplicate_of: int = 0,
        expected: str = "",
        actual: str = "",
    ) -> str:
        """Record the triage verdict. classification is one of known_issue, new_bug, provider_limit, flaky, expected. duplicate_of is the existing issue number for known_issue, else 0. impact is one sentence on who is affected and how."""
        try:
            verdict_obj = TriageVerdict(
                classification=classification.strip().lower(),
                duplicate_of=duplicate_of or None,
                title=title,
                summary=summary,
                area=area,
                repro_steps=repro_steps,
                expected=expected,
                actual=actual,
                impact=impact,
            )
        except ValidationError as exc:
            return f"Invalid verdict, call submit_verdict again with fixed fields: {exc.errors()[:3]}"
        submitted.append(verdict_obj)
        return "Verdict recorded."

    with Agent(
        config_path=config_path,
        name="gauntlet-classifier",
        instructions=(
            "You turn bug-triage notes into a verdict. The failure record comes from a Gauntlet probe: "
            "the probe is the test and the OpenMinion SDK is the code under test, so describe what the SDK "
            "does wrong, not the probe, unless the notes show the probe itself is wrong. Call "
            "submit_verdict exactly once with fields taken only from the notes and the failure record, "
            "then reply 'done'."
        ),
        tools=[submit_verdict],
        session_id=session + "-classify",
    ) as classifier:
        prompt = (
            "Failure record:\n"
            + json.dumps({k: failure.get(k) for k in ("probe_id", "title", "expect", "expected", "actual", "detail", "target", "model", "openminion_version")}, default=str)
            + "\n\nInvestigator notes:\n"
            + notes.text[:3500]
        )
        for attempt in range(2):
            # a fresh session each attempt so the prompt does not grow with history
            run_paced(classifier, prompt, timeout_seconds=240, session_id=f"{session}-classify-{attempt}")
            if submitted:
                verdict = submitted[-1]
                break
            step("classify", f"Attempt {attempt + 1}: no verdict submitted")
            prompt = "Call submit_verdict now; do not reply without calling it.\n\n" + prompt
        if verdict is None:
            verdict = _fallback_verdict(failure, notes.text)
            step("classify", "Fell back to the deterministic verdict")
        else:
            step("classify", f"{verdict.classification}" + (f" of #{verdict.duplicate_of}" if verdict.duplicate_of else ""))

        step("review", "Reviewer subagent is checking the verdict")
        reviewer = subagent(
            classifier,
            name="gauntlet-reviewer",
            instructions=(
                "You review bug triage. Check that the classification and any duplicate number "
                "are supported by the evidence, and that the summary blames the OpenMinion SDK behavior "
                "the probe observed, not the probe. Reply 'APPROVE: <one sentence>' or "
                "'REVISE: <one sentence on what is wrong>'."
            ),
            tools=[lean_tool()],
            timeout_seconds=180,
        )
        review_prompt = (
            "Verdict:\n" + verdict.model_dump_json(indent=1)
            + "\n\nEvidence:\n" + json.dumps({"expected": failure.get("expected"), "actual": failure.get("actual"), "detail": failure.get("detail")}, default=str)
        )
        for attempt in range(3):
            review_text = run_paced(reviewer, review_prompt, session_id=f"{session}-review-{attempt}").text.strip()
            if not _canned(review_text):
                break
            step("review", "OpenMinion returned a canned reply; retrying in a new session")
        else:
            review_text = "UNAVAILABLE: OpenMinion replaced the reviewer's answer with a canned reply three times (#927)."
    step("review", review_text[:400])

    report_md = render_report(failure, verdict, review_text)
    finding_id = store.save_finding(
        run_id=run_id,
        probe_id=probe_id,
        classification=verdict.classification,
        duplicate_of=verdict.duplicate_of,
        title=verdict.title,
        summary=verdict.summary,
        report_md=report_md,
        review=review_text,
        approval="pending" if verdict.classification == "new_bug" else "n/a",
        triage_target=target.id,
        triage_model=target.model,
        triage_session=session,
    )

    # 4. publish a draft, gated by a human approval
    if verdict.classification == "new_bug":
        step("approve", "Waiting for a human to approve saving the bug draft")
        saved: dict = {}

        @tool
        def save_bug_draft(title: str) -> str:
            """Save the reviewed bug report as a markdown draft for the maintainers."""
            DRAFTS.mkdir(parents=True, exist_ok=True)
            path = DRAFTS / f"{run_id}-{probe_id}.md"
            path.write_text(report_md)
            saved["path"] = str(path.relative_to(ROOT))
            return f"saved {saved['path']}"

        decisions: list[bool] = []

        def gate(tool_name: str, args: dict, approval_id: str) -> bool:
            if tool_name != "save_bug_draft":
                return False
            ok = bool(approval and approval(tool_name, {"title": verdict.title, "finding_id": finding_id}, approval_id))
            decisions.append(ok)
            return ok

        for attempt in range(2):
            with Agent(
                config_path=config_path,
                name="gauntlet-publisher",
                instructions="Save the reviewed draft by calling save_bug_draft with its title.",
                tools=[save_bug_draft],
                session_id=f"{session}-publish-{attempt}",
            ) as publisher:
                reply = run_paced(publisher, f"Save the draft titled: {verdict.title}", approval_callback=gate, timeout_seconds=180).text
            if decisions:
                break
            step("approve", f"The publisher never asked for approval ({reply[:80]!r}); retrying in a new session")
        if saved:
            state, note = "approved", f"Draft saved to {saved['path']}"
        elif decisions:
            state, note = "denied", "Draft not saved (denied)"
        else:
            state, note = "pending", "Draft not saved: the publisher agent never asked for approval"
        store.update_finding(finding_id, approval=state, draft_path=saved.get("path"))
        step("approve", note)
    step("done", f"{verdict.classification}" + (f" of #{verdict.duplicate_of}" if verdict.duplicate_of else ""))
    return finding_id


def _fallback_verdict(failure: dict, notes: str) -> TriageVerdict:
    spec = REGISTRY.get(failure["probe_id"])
    related = list(spec.related_issues) if spec else []
    # Only trust a duplicate the investigator named on its "duplicate" line; other
    # issue numbers in the notes are often candidates it ruled out.
    dup = None
    line = re.search(r"duplicate[^\n:]*:\s*([^\n]*)", notes, re.I)
    if line and not re.match(r"\W*(none|no\b|n/a)", line.group(1), re.I):
        dup = next((int(n) for n in re.findall(r"#?(\d{3,5})", line.group(1)) if known_issues.get(int(n))), None)
    if dup is None and not line and related:
        dup = related[0]
    cls = "provider_limit" if failure["status"] == "error" else ("known_issue" if dup else "new_bug")
    return TriageVerdict(
        classification=cls,
        duplicate_of=dup if cls == "known_issue" else None,
        title=f"{failure['title']} ({failure['probe_id']})",
        summary=failure.get("detail") or "",
        area=failure["block"],
        repro_steps=[f"Run: gauntlet run --target {failure['target']} --probes {failure['probe_id']}"],
        expected=failure.get("expected") or failure.get("expect") or "",
        actual=failure.get("actual") or "",
    )


def render_report(failure: dict, verdict: TriageVerdict, review: str) -> str:
    dup = known_issues.get(verdict.duplicate_of) if verdict.duplicate_of else None
    steps = verdict.repro_steps or []
    steps = steps + [
        f"Reproduce with Gauntlet: `gauntlet run --target {failure['target']} --probes {failure['probe_id']}`"
    ]
    lines = [
        f"# {verdict.title}",
        "",
        f"**Classification:** {verdict.classification}"
        + (f" (duplicate of #{dup['number']}: {dup['title']})" if dup else ""),
        f"**Area:** {verdict.area}",
        "",
        "## Environment",
        f"- OpenMinion {failure.get('openminion_version')}, Python SDK",
        f"- Provider target: {failure.get('target')} / model `{failure.get('model')}` ({failure.get('network')})",
        f"- Gauntlet probe: `{failure['probe_id']}` ({failure['block']})",
        "",
        "## Summary",
        verdict.summary,
        "",
        "## Steps to reproduce",
        *[f"{i}. {s}" for i, s in enumerate(steps, 1)],
        "",
        "## Expected",
        verdict.expected or failure.get("expected") or failure.get("expect", ""),
        "",
        "## Actual",
        verdict.actual or failure.get("actual", ""),
        "",
        "## Impact",
        verdict.impact or "-",
        "",
        "## Evidence",
        "```json",
        json.dumps(
            {
                "detail": failure.get("detail"),
                "latency_ms": failure.get("latency_ms"),
                "telemetry": failure.get("telemetry"),
                "evidence": failure.get("evidence"),
            },
            indent=2,
            default=str,
        )[:3000],
        "```",
        "",
        f"_Reviewer subagent: {review}_",
    ]
    return redact("\n".join(lines))
