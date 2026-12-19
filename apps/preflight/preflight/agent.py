"""OpenMinion 0.1 SDK wiring for Preflight.

Two turns per review:
  1. analysis — read-only tools + Pydantic structured output (SubmissionReview)
  2. write    — one approval-gated tool that saves the rendered Markdown report
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from openminion import Agent, AgentOutputValidationError, ProviderError, TurnTimeoutError, tool

from .checks import RepoFacts
from .checks import collect_repo_facts as _collect_repo_facts
from .checks import read_repo_file as _read_repo_file
from .schema import RUBRIC, SubmissionReview, rubric_text

# The SDK truncates Agent(instructions=...) to the per-phase identity budget (~160-220
# tokens), so the identity line stays short and the full rubric plus output contract is
# sent as the user message, which is not truncated.
IDENTITY_LINE = (
    "You are Preflight, a submission-readiness reviewer for builders who ship small agents "
    "on the OpenMinion 0.1 Python SDK. Follow the user message exactly."
)

REVIEW_BRIEF = """Review exactly one repository and return one SubmissionReview.

Rubric — return exactly one Criterion per id, in this order:
{rubric}

Rules:
1. Call `collect_repo_facts` exactly once first. It returns deterministic facts as JSON.
2. Call `read_repo_file` only when the facts are ambiguous (for example README content quality, or whether BUILDING BLOCKS TESTED is concrete). At most three reads.
3. Every `evidence` string must come from tool output. Never invent file names, quotes, links or durations. If something is missing, say it is missing.
4. status: pass = criterion met, warn = partially met, fail = missing or broken.
5. score: start at 100, subtract 12 per fail and 5 per warn, floor at 0.
6. verdict: "ready" when score >= 80 and there are no fails; "needs_work" when score >= 50; otherwise "not_ready".
7. top_fixes: at most three concrete fixes, most important first. Empty list when ready.
8. Your FINAL message must be ONLY one JSON object with ALL of these top-level keys (every key is REQUIRED, even when a value is short):

{{
  "repo": "<repository name>",
  "verdict": "ready" | "needs_work" | "not_ready",
  "score": <integer 0-100>,
  "summary": "<two sentences>",
  "criteria": [
    {{"id": "readme_setup_and_run", "status": "pass|warn|fail", "evidence": "<string>"}},
    ... exactly one object per rubric id above, in the same order ...
  ],
  "top_fixes": ["<string>"],
  "sdk_usage_note": "<one sentence>"
}}

Every criterion object must contain ALL three keys: id, status, evidence. `evidence` is ONE string, never a list, and at most 40 words. All values are strings unless shown otherwise. No prose before or after the JSON, no markdown fences.

Repository to review: {repo}
Start by calling collect_repo_facts, then finish with the SubmissionReview JSON."""

CLOSURE_MARKERS = ("closure judgment unavailable", "turn marked unverified")

ProgressFn = Callable[[str], None]


@dataclass
class ReviewOutcome:
    review: SubmissionReview
    facts: RepoFacts
    report_markdown: str
    report_path: str | None
    written: bool
    meta: dict[str, Any] = field(default_factory=dict)
    attempts: int = 1
    notes: list[str] = field(default_factory=list)


def _slug(text: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return cleaned[:40] or "repo"


def _config_model(config_path: str) -> str:
    try:
        data = json.loads(Path(config_path).read_text(encoding="utf-8"))
        agents = data.get("agents") or {}
        profile = agents.get(data.get("default_agent")) or next(iter(agents.values()), {})
        return str((profile.get("provider_config_overrides") or {}).get("model") or "")
    except Exception:  # noqa: BLE001 - display only
        return ""


def _is_closure_failure(exc: Exception) -> bool:
    if isinstance(exc, AgentOutputValidationError):
        return any(marker in (exc.raw_text or "") for marker in CLOSURE_MARKERS)
    return False


def _summarise_delta(event: Any) -> str | None:
    if not isinstance(event, dict):
        return None
    kind = str(event.get("kind") or event.get("type") or "")
    data = event.get("data") if isinstance(event.get("data"), dict) else event
    if kind in {"status", "phase"}:
        phase = data.get("phase") or data.get("status") or ""
        if phase:
            return f"phase: {phase}"
    if kind in {"tool", "tool_call", "tool_result"}:
        name = data.get("tool_name") or data.get("name") or ""
        if name:
            return f"tool: {name}"
    if kind == "approval":
        return f"approval: {data.get('phase', '')} {data.get('tool_name', '')}".strip()
    return None


def review_repository(
    repo_path: str,
    *,
    config_path: str,
    out_path: str | None = None,
    model: str | None = None,
    session_id: str | None = None,
    approve: bool | Callable[[str, dict, str], bool] = False,
    max_attempts: int = 3,
    timeout_seconds: float = 240.0,
    on_progress: ProgressFn | None = None,
) -> ReviewOutcome:
    """Run the two-turn Preflight workflow against one repository."""

    root = Path(repo_path).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"not a directory: {root}")

    say = on_progress or (lambda _msg: None)
    facts_cache = _collect_repo_facts(str(root))
    slug = _slug(root.name)
    base_session = session_id or f"preflight-{slug}"

    # ---- tools (closures over this repository) -------------------------------
    @tool(min_scope="READ_ONLY", idempotent=True)
    def collect_repo_facts() -> str:
        """Return deterministic repository facts as JSON, including the review rubric."""
        payload = json.loads(facts_cache.to_json())
        # The runtime condenses the user message into task conditions, which can drop
        # part of a long rubric. Repeating it in the tool result keeps it in context.
        payload["rubric"] = [{"id": cid, "requirement": desc} for cid, desc in RUBRIC]
        payload["output_format"] = (
            "Final answer: one JSON object only, keys repo, verdict (ready|needs_work|not_ready), "
            "score (0-100), summary, criteria [{id, status (pass|warn|fail), evidence}], "
            "top_fixes [string], sdk_usage_note"
        )
        return json.dumps(payload, ensure_ascii=False, indent=2)

    @tool(min_scope="READ_ONLY", idempotent=True)
    def read_repo_file(rel_path: str, max_chars: int = 4000) -> str:
        """Read a UTF-8 text file inside the reviewed repository, truncated to max_chars."""
        return _read_repo_file(str(root), rel_path, max_chars=max_chars)

    def _on_delta(event: Any) -> None:
        summary = _summarise_delta(event)
        if summary:
            say(summary)

    schema = json.dumps(SubmissionReview.model_json_schema(), ensure_ascii=False)
    del schema  # kept out of the prompt; the explicit template above proved more reliable
    instructions = IDENTITY_LINE
    prompt = REVIEW_BRIEF.format(rubric=rubric_text(), repo=root)
    review: SubmissionReview | None = None
    last_error: Exception | None = None
    attempts_used = 0
    result_meta: dict[str, Any] = {}

    for attempt in range(1, max_attempts + 1):
        attempts_used = attempt
        turn_session = base_session if attempt == 1 else f"{base_session}-retry{attempt - 1}"
        started = time.time()
        say(f"analysis attempt {attempt}/{max_attempts} · session {turn_session}")
        try:
            with Agent(
                config_path=config_path,
                instructions=instructions,
                tools=[collect_repo_facts, read_repo_file],
                forced_tools=["collect_repo_facts"],
                output_type=SubmissionReview,
                session_id=turn_session,
                model=model,
            ) as agent:
                result = agent.run_stream(
                    prompt,
                    timeout_seconds=timeout_seconds,
                    on_delta=_on_delta,
                )
            review = result.output
            answered = sum(
                1
                for item in review.criteria
                if item.evidence and "did not return this criterion" not in item.evidence
            )
            if answered < len(RUBRIC) - 1 or not review.summary:
                last_error = RuntimeError(
                    "model finished without the review JSON (e.g. answered blocked/clarify): "
                    + (result.text or "")[:200]
                )
                say("model finished without the review JSON; retrying")
                review = None
                continue
            if not review.repo:
                review.repo = root.name
            result_meta = {
                "model": model or _config_model(config_path) or "(agent default)",
                "session_id": result.session_id,
                "run_id": result.run_id,
                "elapsed_ms": int((time.time() - started) * 1000),
                "llm_calls": (result.stats or {}).get("llm_calls"),
                "tool_calls": (result.stats or {}).get("tool_calls"),
                "tokens": (result.stats or {}).get("input_tokens", 0) + (result.stats or {}).get("output_tokens", 0),
                "provider": (result.metadata or {}).get("provider"),
                "llm_call_counts": (result.metadata or {}).get("llm_call_counts_by_purpose"),
            }
            last_error = None
            break
        except AgentOutputValidationError as exc:
            last_error = exc
            if _is_closure_failure(exc):
                say("closure gate returned invalid structured output; retrying the turn")
            else:
                say(f"model output did not validate; retrying ({str(exc)[:120]})")
            continue
        except (ProviderError, TurnTimeoutError) as exc:
            last_error = exc
            say(f"provider/turn error: {type(exc).__name__}; retrying")
            continue

    if review is None:
        raise RuntimeError(f"review failed after {attempts_used} attempt(s): {last_error}")

    # ---- render report --------------------------------------------------------
    from .report import render_report

    notes: list[str] = []
    report_markdown = render_report(review, facts_cache, result_meta)

    # ---- turn 2: approval-gated write ----------------------------------------
    written = False
    target: Path | None = None
    if out_path:
        target = Path(out_path).expanduser()
        if not target.is_absolute():
            target = root / target
        target = target.resolve()
        report_markdown = render_report(review, facts_cache, {**result_meta, "report_path": str(target)})

        state = {"markdown": report_markdown, "target": target, "wrote": False}

        @tool
        def write_report() -> str:
            """Write the rendered Preflight Markdown report to the configured output path."""
            path: Path = state["target"]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(state["markdown"], encoding="utf-8")
            state["wrote"] = True
            return f"wrote {len(state['markdown'])} chars to {path}"

        def approval_callback(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
            say(f"approval requested: {tool_name} ({approval_id})")
            if callable(approve):
                return bool(approve(tool_name, args, approval_id))
            return bool(approve)

        write_instructions = (
            "The Preflight report is rendered and ready. Call the write_report tool exactly once to save it, "
            "then reply with one short sentence confirming the save. Do not call any other tool."
        )
        write_prompt = f"Save the Preflight report for {root.name}. Output path: {target}"
        approval_label = "callback" if callable(approve) else ("allow-once" if approve else "deny")
        say(f"write turn · approval={approval_label}")
        try:
            with Agent(
                config_path=config_path,
                instructions=write_instructions,
                tools=[write_report],
                forced_tools=["write_report"],
                session_id=f"{result_meta.get('session_id', base_session)}-write",
                model=model,
            ) as agent:
                write_result = agent.run(
                    write_prompt,
                    timeout_seconds=timeout_seconds,
                    approval_callback=approval_callback,
                )
            say(f"write turn result: {(write_result.text or '')[:160]}")
        except (AgentOutputValidationError, ProviderError, TurnTimeoutError) as exc:
            # A closure-gate failure can happen after the tool already ran.
            if state["wrote"]:
                notes.append("write turn ended with a closure-gate error after the file was saved")
                say("write turn ended unverified, but the report file was written")
            else:
                notes.append(f"write turn failed: {type(exc).__name__}: {str(exc)[:160]}")
                say(f"write turn failed: {type(exc).__name__}")
        written = bool(state["wrote"]) and target.exists()

    outcome = ReviewOutcome(
        review=review,
        facts=facts_cache,
        report_markdown=report_markdown,
        report_path=str(target) if target else None,
        written=written,
        meta=result_meta,
        attempts=attempts_used,
        notes=notes,
    )
    return outcome
