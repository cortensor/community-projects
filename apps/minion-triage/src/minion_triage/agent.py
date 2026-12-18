"""MinionTriage workflow orchestration.

One triage run is three OpenMinion agent runs sharing one session id, so the
SDK's session/diagnostics machinery sees a single coherent workflow:

1. **Fetch** — an ``Agent`` with the ``fetch_open_issues`` tool
   (``forced_tools`` makes the first model decision the tool call) returns
   the raw issue JSON.
2. **Classify** — one ``Agent`` run per issue with
   ``output_type=IssueTriage`` turns the issue JSON into validated, typed
   triage data (per-issue runs keep prompts small enough for free-tier
   providers with tight prompt caps), plus one short highlights run.
3. **Save** — an ``Agent`` with the ``save_triage_report`` tool writes the
   rendered Markdown. The tool is a local write, so OpenMinion's action
   policy asks the ``approval_callback`` first; the callback logs every
   request it decides on.

Rendering is deterministic code (see :mod:`minion_triage.render`): the model
classifies, code formats.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable

from openminion import Agent, ProviderError

from .models import TriageReport
from .render import render_markdown
from .tools import fetch_open_issues, save_triage_report

LogFn = Callable[[str], None]


def _extract_json_array(text: str) -> list[dict[str, Any]]:
    """Pull the first JSON array out of a model reply (tolerant parsing)."""
    start = text.find("[")
    end = text.rfind("]")
    if start == -1 or end == -1 or end <= start:
        raise ValueError(f"no JSON array found in fetch reply: {text[:200]!r}")
    return json.loads(text[start : end + 1])


def _classify_issue(
    *,
    config_path: str,
    agent_id: str,
    instructions: str,
    repo: str,
    issue: dict,
    session_id: str,
    timeout_seconds: float,
    log: LogFn,
):
    """Classify one issue, with retries and a graceful fallback.

    Retry strategy, in order: (1) same session, feeding the validation
    error back; (2) a fresh session (accumulated session context can make
    the runtime's completion judge refuse); (3) a fresh session with a
    minimal prompt. If every attempt fails, the issue is still reported —
    as an explicit "needs info" fallback entry — because a triage tool
    that drops issues silently is worse than one that marks them.
    """
    from openminion import AgentOutputValidationError

    from .models import IssueTriage

    number = issue.get("number")
    full_prompt = (
        "Task: classify one GitHub issue. Completion condition: a single "
        "JSON object matching the schema in your instructions, nothing else.\n"
        f"Repository: {repo}\nIssue (JSON):\n{json.dumps(issue, ensure_ascii=False)}"
    )
    minimal_prompt = (
        "Routine maintenance triage of a public GitHub issue.\n"
        f"Repository: {repo}\nTitle: {issue.get('title')}\n"
        f"Excerpt: {issue.get('body_excerpt', '')}\n"
        "Classify it per the schema in your instructions."
    )
    attempts = [
        (session_id, full_prompt),
        (f"{session_id}-retry-{number}", full_prompt),
        (f"{session_id}-minimal-{number}", minimal_prompt),
    ]
    prompt = full_prompt
    last_error: Exception | None = None
    for attempt_no, (sess, base_prompt) in enumerate(attempts, start=1):
        if attempt_no == 1:
            prompt = base_prompt
        elif last_error is not None and attempt_no == 2:
            prompt = (
                f"{base_prompt}\n\nYour previous reply failed schema validation: "
                f"{str(last_error)[:300]}\nReply again with the complete JSON "
                "object, all fields present."
            )
        else:
            prompt = base_prompt
        with Agent(
            config_path=config_path,
            agent_id=agent_id,
            instructions=instructions,
            output_type=IssueTriage,
            session_id=sess,
        ) as agent:
            try:
                result = agent.run(prompt, timeout_seconds=timeout_seconds)
            except AgentOutputValidationError as exc:
                last_error = exc
                log(
                    f"      classify #{number} attempt {attempt_no} failed "
                    "validation; retrying"
                )
                continue
        log(
            f"      #{result.output.number} -> {result.output.priority}/"
            f"{result.output.category} (run={result.run_id})"
        )
        return result.output
    log(f"      classify #{number} failed after retries; using fallback entry")
    return IssueTriage(
        number=int(number or 0),
        title=str(issue.get("title", "")),
        category="other",
        priority="P2",
        summary="Classification unavailable in this run.",
        suggested_labels=[],
        needs_info=True,
        rationale=(
            "Automated classification failed after retries "
            f"({type(last_error).__name__}); a maintainer should triage this "
            "issue manually."
        ),
    )


_REFUSAL_MARKERS = (
    "could not safely",
    "restate the current task",
    "required conditions",
)


def _clean_highlights(text: str) -> str | None:
    """Sanitize a highlights reply, or return None if it is unusable.

    Observed failure shapes from the runtime's task scaffolding: the
    completion judge occasionally answers with a refusal ("I could not
    safely update the task conditions..."), and the final text sometimes
    leaks the scaffolding's own tool-call JSON (which still contains a
    usable ``answer`` field). Both are handled here so the report never
    ships scaffolding artifacts as if they were the summary.
    """
    cleaned = text.strip()
    if cleaned.startswith("triage:"):
        cleaned = cleaned[len("triage:") :].strip()
    lowered = cleaned.lower()
    if any(marker in lowered for marker in _REFUSAL_MARKERS):
        return None
    if '"tool_call"' in cleaned or '"tool_calls"' in cleaned:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start != -1 and end > start:
            try:
                payload = json.loads(cleaned[start : end + 1])
            except ValueError:
                return None
            answer = _extract_answer_field(payload)
            if answer:
                return answer.strip()
        return None
    return cleaned or None


def _extract_answer_field(payload: object) -> str | None:
    """Pull a human answer out of leaked scaffolding tool-call JSON."""
    if isinstance(payload, dict):
        for key in ("answer", "final_answer"):
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                return value
        for value in payload.values():
            found = _extract_answer_field(value)
            if found:
                return found
    elif isinstance(payload, list):
        for value in payload:
            found = _extract_answer_field(value)
            if found:
                return found
    return None


def _make_highlights(
    config_path: str,
    agent_id: str,
    session_id: str,
    repo: str,
    items: list,
    timeout_seconds: float,
    log: LogFn,
) -> str:
    """One short model-written summary of the classified items.

    Falls back to a deterministic sentence when the provider call fails —
    highlights are a nicety, not worth failing the whole run over.
    """
    digest = "; ".join(
        f"#{i.number} [{i.priority}/{i.category}] {i.title}" for i in items
    )
    prompt = (
        f"Task: summarize the triage results of repository {repo} for its "
        f"maintainer. Classified issues: {digest}. "
        "Completion condition: reply with two or three plain-text sentences "
        "saying what the maintainer should look at first. No tools, no JSON."
    )
    for attempt in range(2):
        try:
            with Agent(
                config_path=config_path,
                agent_id=agent_id,
                instructions=(
                    "You summarize issue triage results for a maintainer in two or "
                    "three sentences. Plain text, no markdown."
                ),
                session_id=session_id if attempt == 0 else f"{session_id}-hl2",
            ) as agent:
                result = agent.run(prompt, timeout_seconds=timeout_seconds)
            text = _clean_highlights(result.text)
            if text:
                return text
            log("      highlights reply was a refusal/artifact; retrying once")
        except Exception as exc:  # ProviderError and friends
            log(f"      highlights call failed ({exc}); using deterministic fallback")
            break
    top = min(items, key=lambda i: i.priority) if items else None
    if top is None:
        return "No open issues to triage."
    need = sum(1 for i in items if i.needs_info)
    return (
        f"Start with #{top.number} ({top.priority}, {top.category}): {top.title}. "
        f"{need} of {len(items)} issue(s) need more information from the reporter."
    )


def run_triage(
    repo: str,
    limit: int,
    config_path: str,
    out_path: str,
    *,
    agent_id: str = "triage",
    issues_file: str | None = None,
    auto_approve: bool = False,
    interactive: bool = False,
    timeout_seconds: float = 1800.0,
    log: LogFn = print,
) -> TriageReport:
    """Run the full triage workflow and return the validated report."""
    # One session per workflow run: all steps share it, but a batch tool must
    # not drag yesterday's session context into today's prompts (with tight
    # free-tier prompt caps, accumulated session context alone can push a
    # turn over the limit).
    import time

    session_id = (
        f"minion-triage-{re.sub(r'[^A-Za-z0-9]+', '-', repo)}-{int(time.time())}"
    )

    # ---- step 1: fetch -------------------------------------------------
    if issues_file:
        issues = json.loads(Path(issues_file).read_text(encoding="utf-8"))
        log(f"[1/3] loaded {len(issues)} issue(s) from {issues_file} (offline mode)")
    else:
        log(f"[1/3] fetching up to {limit} open issue(s) from {repo} via agent tool call ...")
        with Agent(
            config_path=config_path,
            agent_id=agent_id,
            instructions=(
                "You fetch GitHub issues. Call fetch_open_issues exactly once, "
                "then reply with exactly the JSON the tool returned and nothing else."
            ),
            tools=[fetch_open_issues],
            forced_tools=["fetch_open_issues"],
            session_id=session_id,
        ) as agent:
            result = agent.run(
                f"Fetch the open issues of GitHub repo {repo} (limit {limit}).",
                timeout_seconds=timeout_seconds,
            )
        # Prefer the tool's own captured return value; the model's textual
        # echo of a large JSON document is not a reliable data plane.
        from .tools import LAST_FETCH

        if repo in LAST_FETCH:
            issues = LAST_FETCH[repo]
        else:
            issues = _extract_json_array(result.text)
        log(f"      fetched {len(issues)} issue(s) (run={result.run_id})")

    # ---- step 2: classify (one structured-output run per issue) -------
    # Per-issue runs keep every prompt small: free-tier providers cap the
    # whole prompt (the full-report schema run exceeded a 16,000-character
    # cap), and per-issue classification is easier to validate and retry.
    log(f"[2/3] classifying {len(issues)} issue(s) with structured output ...")
    from .models import IssueTriage

    # Classification runs in its own session: it is a stateless judgement
    # over one issue, and sharing the fetch session would drag the whole
    # fetch transcript (raw issue JSON included) into every classify prompt
    # — enough to breach a 16k-char free-tier prompt cap on its own.
    classify_session = f"{session_id}-classify"
    classify_instructions = (
        "You are an experienced open-source maintainer. Classify the single "
        "GitHub issue in the user's message. Be strict: a crash or data-loss "
        "report is P0/P1; a vague report without reproduction detail gets "
        "needs_info=true.\n"
        "Your final answer must be ONLY a JSON object with exactly these "
        "fields (the SDK validates it against this schema; it does not send "
        "the schema for you):\n"
        '- "number": the issue number (integer)\n'
        '- "title": the issue title, verbatim (string)\n'
        '- "category": one of "bug", "feature", "docs", "question", "other"\n'
        '- "priority": one of "P0", "P1", "P2", "P3"\n'
        '- "summary": one-sentence summary (string)\n'
        '- "suggested_labels": up to three label names (array of strings)\n'
        '- "needs_info": true/false\n'
        '- "rationale": why this category and priority (string)\n'
        "No other fields, no prose around the JSON."
    )
    from openminion import AgentOutputValidationError

    items: list[IssueTriage] = []
    for issue in issues:
        # Empirically (see WHAT_WE_LEARNED.md), a shared classify session
        # outperformed per-issue sessions on this runtime/provider combo,
        # so issues share one session; the retry ladder inside
        # _classify_issue still escalates to fresh sessions per issue.
        items.append(
            _classify_issue(
                config_path=config_path,
                agent_id=agent_id,
                instructions=classify_instructions,
                repo=repo,
                issue=issue,
                session_id=classify_session,
                timeout_seconds=timeout_seconds,
                log=log,
            )
        )

    highlights = _make_highlights(
        config_path, agent_id, classify_session, repo, items, timeout_seconds, log
    )
    report = TriageReport(
        repo=repo, issue_count=len(items), items=items, highlights=highlights
    )
    log(f"      classified {report.issue_count} issue(s) in session {session_id}")

    # ---- step 3: save (approval-gated write) ---------------------------
    markdown = render_markdown(report)
    decisions: list[str] = []

    def approval_callback(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        if auto_approve:
            decision = True
        elif interactive:
            answer = input(
                f"Approve tool {tool_name} (writes {args.get('path')})? [y/N] "
            ).strip().lower()
            decision = answer in ("y", "yes")
        else:
            decision = False
        decisions.append(f"{tool_name}: {'approved' if decision else 'denied'} ({approval_id})")
        log(f"      approval requested for {tool_name} -> {'approved' if decision else 'DENIED'}")
        return decision

    log(f"[3/3] saving report to {out_path} via approval-gated tool call ...")
    with Agent(
        config_path=config_path,
        agent_id=agent_id,
        instructions=(
            "You save files. Call save_triage_report exactly once with the path and "
            "markdown given by the user, then confirm in one sentence."
        ),
        tools=[save_triage_report],
        forced_tools=["save_triage_report"],
        session_id=session_id,
    ) as agent:
        save_result = agent.run(
            f"Save the triage report.\npath: {out_path}\nmarkdown:\n{markdown}",
            timeout_seconds=timeout_seconds,
            approval_callback=approval_callback,
        )
    log(f"      save step finished: {save_result.text.strip()[:160]}")
    if not Path(out_path).exists():
        log("      NOTE: report file was not written (approval denied or tool not run).")
        log("      The rendered report is still returned to the caller.")
    return report
