"""The OpenMinion side: one bounded agent run per issue authors and trial-runs the acceptance probe."""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from openminion import Agent, ProviderError, TurnTimeoutError, subagent

from .models import IssueCase, Thread
from .prompts import AUTHOR_IDENTITY, author_task, continue_task
from .tools import CaseTools

DIAG_KEYS = ("provider", "model", "llm_calls_count", "tool_calls_count", "llm_call_counts_by_purpose",
             "total_input_tokens_used", "total_output_tokens_used", "total_tokens_used", "elapsed_ms",
             "tool_loop_termination_reason", "finish_reason", "respond_kind")


def config_path() -> str:
    return os.environ.get("TALLYMAN_CONFIG", str(Path(".openminion") / "agents.json"))


def session_id_for(n: int) -> str:
    return f"tallyman-issue-{n}"


@dataclass
class AuthorResult:
    script: str | None
    summary: str = ""
    reply: str = ""
    error: str | None = None
    trials: list[dict[str, Any]] = field(default_factory=list)
    approvals: list[dict[str, Any]] = field(default_factory=list)
    diagnostics: dict[str, Any] = field(default_factory=dict)


def rescue_script(text: str) -> str | None:
    """The last ```python block in a reply that prints CHECK lines, if any."""
    import re
    blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", text or "", re.S)
    good = [b for b in blocks if "CHECK" in b and "print" in b]
    return good[-1] if good else None


def clerk(model: str | None = None) -> Agent:
    """The parent agent a sweep delegates from: it owns the config, model choice and runtime."""
    return Agent(config_path=config_path(), model=model, name="tallyman",
                 instructions="You coordinate release-acceptance checks for shipped openminion fixes.")


def author_probe(case: IssueCase, thread: Thread, *, model: str | None = None, parent: Agent | None = None,
                 timeout_seconds: float = 900, max_trials: int = 5, max_attempts: int = 3,
                 log: Callable[[str], None] = lambda m: None) -> AuthorResult:
    """Author the probe in up to `max_attempts` single-turn attempts.

    Each attempt is one long turn in its own session (`tallyman-issue-N-aK`). A follow-up message in the same
    session must carry a valid task-context amendment, which smaller models often get wrong and the runtime then
    answers with a canned "restate the task" reply (upstream #719/#870/#895). A fresh session per attempt avoids
    that; the previous attempt's trial table is handed over in the new message instead.
    """
    assert case.r_fix, "author_probe needs a shipped case"
    box = CaseTools(case=case, thread=thread, max_trials=max_trials, log=log)
    tools = box.build()
    started = time.time()
    result = AuthorResult(script=None)
    attempts: list[dict[str, Any]] = []
    compact = False
    for k in range(1, max_attempts + 1):
        sid = f"{session_id_for(case.number)}-a{k}"
        # After a canned "restate the task" reply (upstream #719) the next attempt drops the quoted issue text from
        # the message; the agent still reads the thread with tally_read_issue.
        message = (author_task(case.number, case.title, case.r_prev, case.r_fix) if compact else
                   author_task(case.number, case.title, case.r_prev, case.r_fix, case.acceptance_note, thread.body))
        if box.trials:
            message += "\n\n" + continue_task(case.number, box.trials[-1]["table"], max_trials - len(box.trials))
            message += "\n\nThe previous attempt's last script:\n```python\n" + box.trials[-1]["script"][:5000] + "\n```"
        if parent is not None:
            worker = subagent(parent, instructions=AUTHOR_IDENTITY, model=model, tools=tools,
                              name=f"probe-author-{case.number}", timeout_seconds=int(timeout_seconds))
        else:
            worker = Agent(config_path=config_path(), model=model, instructions=AUTHOR_IDENTITY, tools=tools,
                           name=f"probe-author-{case.number}", session_id=sid)
        events: list[str] = []

        def on_delta(event: object) -> None:  # streamed progress; kinds only, content stays in the session
            kind = event.get("kind") or event.get("type") if isinstance(event, dict) else type(event).__name__
            events.append(str(kind))

        if k > 1:  # a new attempt gets a fresh, smaller read allowance
            box.reads_since_trial = max(0, box.first_read_budget - box.read_budget_after_trial)
        log(f"  attempt {k}/{max_attempts} · session {sid}")
        try:
            with worker:
                r = worker.run_stream(message, session_id=sid, timeout_seconds=timeout_seconds,
                                      approval_callback=box.approval_callback, on_delta=on_delta)
            md = r.metadata or {}
            attempts.append({"attempt": k, "session_id": sid, "run_id": r.run_id, "thread_id": r.thread_id,
                             "run_state": r.run_state, "stats": r.stats, "reply": r.text[:600],
                             "stream_events": len(events), "stream_kinds": sorted(set(events)),
                             **{key: md.get(key) for key in DIAG_KEYS if key in md}})
            result.reply = r.text
            if "could not safely update the task conditions" in (r.text or ""):
                compact = True
                log("    tallyman · canned 'restate the task' reply; next attempt uses a compact message")
            rescued = rescue_script(r.text)
            if rescued and not box.submitted and len(box.trials) < max_trials:
                # The model wrote the probe into its reply instead of calling the runner: run it for it, so the
                # next attempt starts from a real trial table instead of from scratch.
                log("    tallyman · the reply contains a probe; trial-running it")
                box.run_trial(rescued)
        except (ProviderError, TurnTimeoutError) as exc:
            result.error = f"{type(exc).__name__}: {getattr(exc, 'code', '')} {getattr(exc, 'message', exc)}"
            attempts.append({"attempt": k, "session_id": sid, "error": result.error})
        if box.submitted or len(box.trials) >= max_trials:
            break
    result.diagnostics = {"attempts": attempts, "wall_seconds": round(time.time() - started, 1),
                          "requested_model": model}
    result.trials, result.approvals = box.trials, box.approvals
    if box.submitted:
        result.script, result.summary = box.submitted["script"], box.submitted["summary"]
    elif box.trials:  # no submission: keep the last trial-run script as the candidate
        result.script = box.trials[-1]["script"]
        result.summary = "(not submitted by the agent; last trial-run script)"
    return result
