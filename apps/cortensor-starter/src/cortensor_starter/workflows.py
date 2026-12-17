"""The example agent's one workflow: explain an error.

Paste an error. The starter searches OpenMinion's public tracker first (no model,
about a second), so you see the closest issues at once. Then two agent turns:

1. Check: the agent reads the best match with `read_issue`, decides whether it is the
   same problem, and answers in six labeled lines with the issue and its workaround.
   An answer given without reading any issue, or a turn OpenMinion stops without an
   answer, is retried once in a fresh session.
2. Draft, when no issue the agent named repeats the error: the same session continues
   with one tool, `save_report_draft`. OpenMinion's action policy sends that write to
   your approval callback first, so nothing is saved unless you say yes. A small model
   sometimes writes the report in its reply instead; it is asked once to call the tool,
   and if it still does not, the starter offers to save its text through the same
   approval and the same tool.

The code checks the answer against what the tools actually returned, and every turn
leaves a receipt.
"""

from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from . import diagnose
from . import receipts as receipts_mod
from .issues import IssueHit, IssueSource
from .net import make_client
from .paths import StarterPaths, use_project_home
from .profiles import configured_model
from .prompts import (
    CHECK_INSTRUCTIONS,
    DRAFT_INSTRUCTIONS,
    DRAFT_NUDGE,
    FORMAT_INSTRUCTIONS,
    Verdict,
    build_check_message,
    build_draft_message,
    format_nudge,
    parse_verdict,
)
from .receipts import Receipt
from .runtime import StarterRuntime
from .tools import ToolLog, build_tools, environment_facts, load_cortensor_notes, match_notes

__all__ = ["explain_error", "parse_verdict", "ExplainOutcome"]

Approver = Callable[[str, dict[str, Any]], bool]
CandidateHook = Callable[[list[IssueHit], str], None]
ProgressHook = Callable[[float, str], None]

# Whole-turn budget per profile. One tool turn makes 7 to 15 model calls on 0.1.26.
TURN_TIMEOUT_SECONDS = {"offline": 60, "local": 900, "portal": 2400, "router": 2400}


@dataclass
class TurnResult:
    receipt: Receipt
    reply: str = ""
    verdict: Verdict | None = None
    declined: bool = False
    warnings: list[str] = field(default_factory=list)
    drafts: list[str] = field(default_factory=list)
    read_any: bool = False
    quote: str = ""  # a phrase from the error that the named issue repeats
    recovered: bool = False  # the verdict was rebuilt from a free-text answer plus evidence
    workaround_conflict: str = ""  # the issue's own statement that the workaround fails
    conflict_flag: str = ""  # the flag that statement is about
    conflict_issue: int = 0  # the issue that reports it failing
    working_instead: str = ""  # the same issue's statement that a sibling command works
    conflict_in: str = ""  # which part of the answer: "workaround", "next step" or "answer"
    log: ToolLog | None = None  # what the tools saw, to seed a follow-up turn


def recover_verdict(reply: str, error_text: str, issue_texts: dict[int, str]) -> tuple[Verdict, str] | None:
    """Rebuild a verdict from a free-text answer, only when code can confirm it.

    Small models sometimes close the turn in prose ("... GitHub issue #603.") instead of the
    six lines. When the prose names exactly one issue the agent read, and that issue repeats a
    phrase of the error, the answer and the evidence agree, so it counts as known.
    """
    named = [number for number in mentioned_issues(reply) if number in issue_texts]
    if len(named) != 1:
        return None
    quote = quoted_phrase(error_text, issue_texts[named[0]])
    if not quote:
        return None
    return Verdict(known=True, issue=named[0], confidence="medium"), quote


@dataclass
class ExplainOutcome:
    receipt: Receipt  # the check turn that gave the answer
    receipts: list[Receipt] = field(default_factory=list)  # every turn, in order
    candidates: list[IssueHit] = field(default_factory=list)
    candidate_source: str = ""
    verdict: Verdict | None = None
    match: str = ""  # strong, possible, none ("" without a verdict)
    evidence: str = ""  # a phrase from the error that the named issue repeats
    recovered: bool = False  # the verdict came from a free-text answer confirmed by evidence
    workaround_conflict: str = ""  # the issue's own statement that the suggested workaround fails
    conflict_flag: str = ""  # the flag that statement is about
    conflict_issue: int = 0  # the issue that reports it failing
    working_instead: str = ""  # the same issue's statement that a sibling command works
    conflict_in: str = ""  # which part of the answer: "workaround", "next step" or "answer"
    reply: str = ""
    draft_reply: str = ""  # the draft turns' own replies, for --raw
    drafted: bool = False  # a draft turn ran
    saved_from_text: bool = False  # the draft is the agent's reply text, saved after approval
    declined: bool = False  # the developer declined the draft write
    warnings: list[str] = field(default_factory=list)
    drafts: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def strip_agent_prefix(text: str, agent_name: str) -> str:
    """Drop a leading "<agent>: " that OpenMinion adds to some replies (openminion#1022)."""
    stripped = text.lstrip()
    if stripped.lower().startswith(f"{agent_name.lower()}:"):
        return stripped[len(agent_name) + 1 :].lstrip()
    return text


_ISSUE_REF = re.compile(r"#(\d{2,5})\b")
DECLINED_REPLY = "Confirmation denied"

# OpenMinion ends some turns with its own stop message instead of an answer, for example
# "[act] closure judgment unavailable; turn marked unverified and stopped." (openminion#1021)
# or "[act] repeated identical tool calls detected without reaching a final answer."
_RUNTIME_STOP = re.compile(r"^\s*\[(act|plan|judge|brain)[^\]]*\]\s")


def is_runtime_stop(reply: str) -> bool:
    return bool(_RUNTIME_STOP.match(reply))


def mentioned_issues(text: str) -> list[int]:
    """Issue numbers written as #123 in a free-text answer."""
    return sorted({int(number) for number in _ISSUE_REF.findall(text)})


def evidence_numbers(candidates: list[IssueHit], log: ToolLog) -> set[int]:
    """Issue numbers the agent was actually shown: the candidates and tool results."""
    numbers = {hit.number for hit in candidates}
    for call in log.calls:
        numbers.update(int(n) for n in call.get("hits", []) or [])
        if call.get("tool") == "read_issue" and call.get("found"):
            numbers.add(int(call["number"]))
    return numbers


def check_numbers(numbers: list[int], candidates: list[IssueHit], log: ToolLog) -> list[str]:
    """Warnings for issue numbers that no search or read returned."""
    seen = evidence_numbers(candidates, log)
    return [
        f"The agent named #{number}, which no search or read returned. Treat it as unverified."
        for number in numbers
        if number not in seen
    ]


def check_verdict(verdict: Verdict, candidates: list[IssueHit], log: ToolLog) -> list[str]:
    """Warnings when the answer is not backed by what the tools returned."""
    warnings = check_numbers([verdict.issue] if verdict.issue is not None else [], candidates, log)
    read = {int(call["number"]) for call in log.calls if call.get("tool") == "read_issue" and call.get("found")}
    if verdict.known and verdict.issue is not None and verdict.issue not in read:
        warnings.append(f"The agent did not read #{verdict.issue} before naming it; open the link to confirm.")
    if not read and candidates:
        warnings.append("The agent answered without reading any issue, so this is its guess, not a lookup.")
    return warnings


_WORD = re.compile(r"[a-z0-9_]+(?:[-./][a-z0-9_]+)*")
_FILLER = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "for", "from", "has", "have", "in", "is",
    "it", "its", "not", "of", "on", "or", "that", "the", "this", "to", "was", "were", "with",
}


def quoted_phrase(error_text: str, issue_text: str, min_words: int = 3) -> str:
    """The longest run of words from the error that the issue text repeats, or "".

    Returned as it appears in the error. A run counts only with at least two words that are
    not filler ("belongs to target" counts, "is not a" does not). This is the code's own
    evidence for a match, independent of what the model concluded.
    """
    spans = list(_WORD.finditer(error_text.lower()))[:400]
    error_words = [span.group(0) for span in spans]
    issue_words = _WORD.findall(issue_text.lower())[:6000]
    best_len, best_end = 0, 0
    previous = [0] * (len(issue_words) + 1)
    for i, word in enumerate(error_words, start=1):
        current = [0] * (len(issue_words) + 1)
        for j, other in enumerate(issue_words, start=1):
            if word == other:
                current[j] = previous[j - 1] + 1
                run = error_words[i - current[j] : i]
                if current[j] > best_len and sum(w not in _FILLER for w in run) >= 2:
                    best_len, best_end = current[j], i
        previous = current
    if best_len < min_words:
        return ""
    return error_text[spans[best_end - best_len].start() : spans[best_end - 1].end()]


def covers_error(error_text: str, phrase: str) -> bool:
    """True when the phrase is the whole error, word for word."""
    return bool(phrase) and _WORD.findall(phrase.lower()) == _WORD.findall(error_text.lower())


_FLAG = re.compile(r"(?<![\w-])--[a-z][a-z0-9-]*[a-z0-9]")
_FAILS = re.compile(
    r"\b(rc|exit(?: code)?)\s*[=:]?\s*[1-9]\d*\b"
    r"|\b(fails?|failed|cannot|can't|does not|doesn't|not recover|same (error|exception|valueerror|traceback))\b",
    re.IGNORECASE,
)
_WORKS = re.compile(r"\b(rc|exit(?: code)?)\s*[=:]?\s*0\b|\b(works?|worked|succeeds?|recovers)\b", re.IGNORECASE)


def _statements(text: str) -> list[str]:
    """Table rows whole and prose split into clauses, so a result stays with its subject."""
    units: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("|"):
            units.append(line)
        else:
            units.extend(part.strip() for part in re.split(r";|(?<=[.!?])\s+", line) if part.strip())
    return units


def contradicted_flag(text: str, issue_text: str) -> tuple[str, str]:
    """A flag in the text that the issue reports failing, with the issue's statement.

    A flag counts as contradicted when a row or clause of the issue that names it reports a
    failure and none that names it reports success. llama3.1:8b twice offered #603's
    `--reset-session` as the workaround, and #603's results table shows it failing.
    """
    statements = _statements(issue_text)
    for flag in dict.fromkeys(_FLAG.findall(text)):
        pattern = re.compile(rf"(?<![\w-]){re.escape(flag)}(?![\w-])")
        named = [statement for statement in statements if pattern.search(statement)]
        failing = [statement for statement in named if _FAILS.search(statement)]
        if failing and not any(_WORKS.search(statement) for statement in named):
            return flag, failing[0][:240]
    return "", ""


def contradicting_statement(workaround: str, issue_text: str) -> str:
    """The issue's own statement that the workaround's flag fails, or ""."""
    return contradicted_flag(workaround, issue_text)[1]


def working_instead(flag: str, failing: str, issue_text: str) -> str:
    """The issue's own statement that a sibling of the failing command works, or "".

    Siblings share another flag with the failing statement: in #603 the row
    `run --session cli-run --reset-session` fails with rc=1 and the row
    `run --session <new-id>` works with rc=0.
    """
    others = [other for other in dict.fromkeys(_FLAG.findall(failing)) if other != flag]
    for statement in _statements(issue_text):
        if statement == failing or not _WORKS.search(statement) or _FAILS.search(statement):
            continue
        if any(re.search(rf"(?<![\w-]){re.escape(other)}(?![\w-])", statement) for other in others):
            return statement[:240]
    return ""


def match_strength(verdict: Verdict | None, quote: str) -> str:
    """"strong", "possible", "none", or "" without a verdict.

    Strong needs both: the agent says known with medium or high confidence, and the issue
    repeats a phrase from the error. Anything else the agent calls known is "possible".
    """
    if verdict is None:
        return ""
    if not verdict.known:
        return "none"
    return "strong" if quote and verdict.confidence != "low" else "possible"


def wants_draft(verdict: Verdict | None, quote: str) -> bool:
    """Draft a report unless the issue the agent named repeats the error.

    The code decides, not the model's confidence: a small model called an unrelated issue a
    match with high confidence. A draft is only saved if the developer approves it.
    """
    return verdict is not None and (not verdict.known or not quote)


_SECTION_HEAD = re.compile(
    r"^[\s#>*_\-]*(summary|steps to reproduce|expected|actual)(?:\s+(?:behaviou?r|result))?[\s*_]*(?::|$)",
    re.IGNORECASE,
)
_TITLE_LINE = re.compile(r"^[\s#>*_\-]*(?:draft\s+)?title[\s*_]*:[\s*_]*(.+?)[\s*_.]*$", re.IGNORECASE)


def report_from_text(reply: str) -> tuple[str, str] | None:
    """A bug report the agent wrote in its reply instead of calling the tool, as (title, body).

    Needs three of the four sections the instructions ask for, so an ordinary answer is
    never taken for a report. The body starts at the first section; a "Title:" line
    becomes the title, else the summary's first line does.
    """
    title = ""
    body: list[str] = []
    sections: set[str] = set()
    for line in reply.strip().splitlines():
        named = _TITLE_LINE.match(line)
        if named:
            title = title or named.group(1).strip()
            continue
        head = _SECTION_HEAD.match(line)
        if head:
            sections.add(head.group(1).lower())
        if sections:
            body.append(line.rstrip())
    if len(sections) < 3:
        return None
    if not title:
        for line in body:
            if _SECTION_HEAD.match(line):
                inline = line.split(":", 1)[1] if ":" in line else ""
                line = inline
            text = line.strip().strip("*_#>- ").strip()
            if text:
                title = text
                break
    title = title[:100].rstrip(" .")
    return (title, "\n".join(body).strip()) if title else None


def describe_event(event: Any) -> str | None:
    """One short line for a run_stream progress event, or None to skip it."""
    if isinstance(event, dict):
        name = str(event.get("tool_name", "") or "tool")
        if event.get("kind") == "tool_started":
            args = event.get("args") or {}
            shown = ", ".join(f"{key}={str(value)[:40]!r}" for key, value in args.items() if key != "body")
            return f"calls {name}({shown})"
        if event.get("kind") == "tool_completed":
            return f"{name} returned"
        return None
    label = str(getattr(event, "label", "") or "").strip()
    return label or None


_SPACES = re.compile(r"\s+")


def _turn_ids(found: dict[str, tuple[str, str]], session_id: str) -> tuple[str, str] | None:
    """This turn's ids from OpenMinion's failure log line (only this turn was listened to)."""
    return found.get(session_id) or next(reversed(found.values()), None)


def _error_text(exc: BaseException) -> str:
    code = str(getattr(exc, "code", "") or type(exc).__name__)
    message = _SPACES.sub(" ", str(getattr(exc, "message", "") or exc)).strip()
    return f"{code}: {message[:400]}"


def _new_session() -> str:
    return f"explain-{uuid.uuid4().hex[:12]}"


def retry_reason(turn: TurnResult, candidates: list[IssueHit]) -> str:
    """Why a check turn deserves one more try, or "" when it does not.

    Provider errors and timeouts are not retried: the receipt says what failed, and a
    second request to a route that just failed rarely helps.
    """
    if turn.receipt.outcome == "turn_failed":
        return "OpenMinion stopped the turn without an answer"
    if turn.receipt.outcome != "ok":
        return ""
    if candidates and not turn.read_any and not turn.drafts and not turn.declined:
        return "the agent answered without reading an issue"
    return ""


@dataclass
class _Turns:
    """Runs agent turns that share one runtime, issue source and approval callback."""

    paths: StarterPaths
    profile: str
    model: str
    source: IssueSource
    notes: list[dict[str, Any]]
    approve: Approver
    progress: Callable[[str], None]
    error_text: str
    candidates: list[IssueHit]
    provider_error: type[BaseException]
    timeout_error: type[BaseException]
    model_override: str = ""  # another model on the profile's route, for this run only

    def run(
        self,
        runtime: StarterRuntime,
        *,
        step: str,
        attempt: int,
        instructions: str,
        message: str,
        tool_names: list[str],
        session_id: str,
        seed: ToolLog | None = None,
    ) -> TurnResult:
        receipt = Receipt(
            command="explain", step=step, attempt=attempt, profile=self.profile, model=self.model, outcome="error"
        )
        turn = TurnResult(receipt=receipt)
        log = ToolLog()
        if seed is not None:  # a follow-up turn in the same session knows what was already read
            log.calls.extend(seed.calls)
            log.issue_texts.update(seed.issue_texts)
        seeded = len(log.calls)
        started = time.monotonic()
        started_at = datetime.now(timezone.utc).isoformat()  # to find this turn's events later
        failed_phase = [False]

        def approval_callback(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
            decision = bool(self.approve(tool_name, dict(args)))
            receipt.approvals.append({"tool": tool_name, "approved": decision, "approval_id": approval_id})
            return decision

        def on_delta(event: Any) -> None:
            if str(getattr(event, "status_key", "") or "") == "error":  # the "Turn failed." phase
                failed_phase[0] = True
            line = describe_event(event)
            if line:
                self.progress(line)

        facts = environment_facts(self.error_text, self.profile, self.model)
        by_name = {tool.__name__: tool for tool in build_tools(self.source, self.paths.drafts, self.notes, log, facts)}
        result: Any = None
        failed_ids: dict[str, tuple[str, str]] = {}  # OpenMinion's ids for a turn that raises
        try:
            with diagnose.failed_turn_ids(failed_ids):
                override = {"model": self.model_override} if self.model_override else {}
                agent = runtime.agent(
                    **override,
                    instructions=instructions,
                    agent_id=self.profile,
                    tools=[by_name[name] for name in tool_names],
                    # No forced_tools: Ollama does not enforce it (openminion#724), and forced
                    # runs answered in prose. The candidate list in the message grounds the read.
                    session_id=session_id,
                )
                result = agent.run_stream(
                    message,
                    on_delta=on_delta,
                    approval_callback=approval_callback,
                    timeout_seconds=TURN_TIMEOUT_SECONDS.get(self.profile, 900),
                )
        except self.provider_error as exc:
            receipt.outcome = "provider_error"
            receipt.error = _error_text(exc)
            receipts_mod.from_exception(receipt, exc, _turn_ids(failed_ids, session_id))
        except self.timeout_error as exc:
            receipt.outcome = "timeout"
            receipt.error = _error_text(exc)
            receipts_mod.from_exception(receipt, exc, _turn_ids(failed_ids, session_id))
        except Exception as exc:  # noqa: BLE001 - every failure gets a receipt
            receipt.outcome = "error"
            receipt.error = _error_text(exc)

        if result is not None:
            receipts_mod.from_result(receipt, result)
            reply = strip_agent_prefix(str(result.text or ""), self.profile)
            state = str(getattr(result, "run_state", "") or "completed")
            receipt.outcome = "ok" if state == "completed" else state
            verdict = parse_verdict(reply) if step == "check" else None
            if is_runtime_stop(reply) or (failed_phase[0] and verdict is None):
                receipt.outcome = "turn_failed"
                receipt.error = _SPACES.sub(" ", reply)[:300]
                # The run only says "closure judgment unavailable"; the store says why.
                causes = diagnose.closure_gate_errors(diagnose.sessions_db(self.paths), session_id, started_at)
                receipt.cause = "; ".join(causes)[:400]
            elif reply.startswith(DECLINED_REPLY):
                turn.reply = reply
                turn.declined = True
            else:
                turn.reply = reply
                turn.verdict = verdict
                if step == "check":
                    receipt.structured_output = "valid" if verdict else "invalid"
                    turn.warnings = (
                        check_verdict(verdict, self.candidates, log)
                        if verdict is not None
                        else check_numbers(mentioned_issues(reply), self.candidates, log)
                    )
                    if verdict is None and (recovered := recover_verdict(reply, self.error_text, log.issue_texts)):
                        turn.verdict, turn.quote = recovered
                        turn.recovered = True
                        receipt.structured_output = "recovered"
                    elif verdict is not None and verdict.issue in log.issue_texts:
                        # The code's own evidence; match_strength turns it into strong or possible.
                        turn.quote = quoted_phrase(self.error_text, log.issue_texts[verdict.issue])
                    # A workaround the issue itself reports failing: the parsed workaround and
                    # next step against the named issue, or a prose answer against every issue
                    # read. (Dec 16: llama3.1:8b gave #603's working workaround, then a next
                    # step with `--reset-session`, the flag #603's own table shows failing.)
                    if verdict is not None:
                        parts = (("workaround", verdict.workaround), ("next step", verdict.next_step))
                        checks = [(text, verdict.issue, part) for part, text in parts if text]
                    else:
                        checks = [(reply, number, "answer") for number in log.issue_texts]
                    for text, number, part in checks:
                        issue_text = log.issue_texts.get(number or 0, "")
                        flag, statement = contradicted_flag(text, issue_text)
                        if statement:
                            turn.conflict_flag, turn.workaround_conflict, turn.conflict_issue = flag, statement, number
                            turn.working_instead = working_instead(flag, statement, issue_text)
                            turn.conflict_in = part
                            break

        receipt.wall_seconds = round(time.monotonic() - started, 1)
        own_calls = log.calls[seeded:]
        receipt.tools_used = own_calls
        # Count from the tools themselves: on 2026-12-14 OpenMinion's stats said 1 tool call
        # for a turn that ran read_issue twice, after the closure judge continued the turn.
        receipt.runtime_tool_calls = receipt.tool_calls
        receipt.tool_calls = max(receipt.tool_calls, len(own_calls))
        turn.log = log
        turn.read_any = any(call.get("tool") == "read_issue" and call.get("found") for call in log.calls)
        turn.drafts = list(log.saved_drafts)
        if step == "check":
            receipt.grounded = bool(turn.reply) and turn.read_any and not turn.warnings
            receipt.match = match_strength(turn.verdict, turn.quote)
        else:
            receipt.grounded = bool(turn.drafts)
        receipts_mod.append(self.paths.receipts, receipt)
        return turn

    def save_text(self, title: str, body: str) -> TurnResult:
        """Save a report the agent wrote in its reply, with the same approval and the same tool.

        No model runs here. The receipt has step "draft-save" and zero model calls, so the
        record shows that the starter, not an agent tool call, did this write.
        """
        receipt = Receipt(command="explain", step="draft-save", profile=self.profile, model=self.model, outcome="ok")
        turn = TurnResult(receipt=receipt)
        log = ToolLog()
        started = time.monotonic()
        facts = environment_facts(self.error_text, self.profile, self.model)
        tools = {tool.__name__: tool for tool in build_tools(self.source, self.paths.drafts, self.notes, log, facts)}
        args = {"title": title, "body": body}
        decision = bool(self.approve("save_report_draft", dict(args)))
        receipt.approvals.append({"tool": "save_report_draft", "approved": decision, "approval_id": "starter"})
        if decision:
            tools["save_report_draft"](**args)
        else:
            turn.declined = True
        receipt.wall_seconds = round(time.monotonic() - started, 1)
        receipt.tools_used = log.calls
        receipt.tool_calls = len(log.calls)
        turn.drafts = list(log.saved_drafts)
        receipt.grounded = bool(turn.drafts)
        receipts_mod.append(self.paths.receipts, receipt)
        return turn


def _use_check(outcome: ExplainOutcome, check: TurnResult) -> None:
    """Make a check turn the answer the developer sees."""
    outcome.receipt = check.receipt
    outcome.reply, outcome.verdict, outcome.warnings = check.reply, check.verdict, check.warnings
    outcome.evidence, outcome.recovered = check.quote, check.recovered
    outcome.workaround_conflict, outcome.conflict_flag = check.workaround_conflict, check.conflict_flag
    outcome.conflict_issue, outcome.working_instead = check.conflict_issue, check.working_instead
    outcome.conflict_in = check.conflict_in
    outcome.match = match_strength(check.verdict, check.quote)


def explain_error(
    error_text: str,
    *,
    paths: StarterPaths,
    profile: str,
    approve: Approver,
    issue_mode: str = "live",
    session_id: str | None = None,
    on_candidates: CandidateHook | None = None,
    on_progress: ProgressHook | None = None,
    retries: int = 1,
    model_override: str = "",
) -> ExplainOutcome:
    """Explain one error: search in code, then a check turn and, if nothing matched, a draft turn.

    `model_override` runs the profile's route with another model for this run only, for
    example `gemma4` on Portal (`openminion.Agent(model=...)`).
    """
    use_project_home(paths)
    from openminion import ProviderError, TurnTimeoutError

    model = model_override or configured_model(paths, profile)
    started = time.monotonic()
    last_line = [""]

    def progress(line: str) -> None:
        if on_progress is not None and line != last_line[0]:
            last_line[0] = line
            on_progress(time.monotonic() - started, line)

    outcome = ExplainOutcome(
        receipt=Receipt(command="explain", step="check", profile=profile, model=model, outcome="error")
    )
    with make_client(timeout=15.0) as client:
        source = IssueSource(client, paths.data, mode=issue_mode)
        notes = load_cortensor_notes(paths.data)

        # Step 1, no model: the closest issues, shown at once.
        outcome.candidates = source.search(error_text, limit=5)
        outcome.candidate_source = source.last_source
        if on_candidates is not None:
            on_candidates(outcome.candidates, outcome.candidate_source)

        label = "live GitHub search" if outcome.candidate_source == "live" else "bundled snapshot"
        message = build_check_message(
            error_text,
            outcome.candidates,
            label,
            datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            match_notes(notes, error_text),
        )
        # With candidates in the message a small model does best with one tool to read
        # them. Searching is only offered when the code search found nothing.
        check_tools = ["read_issue"] if outcome.candidates else ["search_known_issues", "read_issue"]
        turns = _Turns(
            paths=paths,
            profile=profile,
            model=model,
            source=source,
            notes=notes,
            approve=approve,
            progress=progress,
            error_text=error_text,
            candidates=outcome.candidates,
            provider_error=ProviderError,
            timeout_error=TurnTimeoutError,
            model_override=model_override,
        )
        try:
            runtime = StarterRuntime(paths)
        except Exception as exc:  # noqa: BLE001 - a runtime that cannot start still gets a receipt
            outcome.receipt.outcome = "provider_error" if isinstance(exc, ProviderError) else "error"
            outcome.receipt.error = _error_text(exc)
            outcome.receipt.wall_seconds = round(time.monotonic() - started, 1)
            receipts_mod.append(paths.receipts, outcome.receipt)
            outcome.receipts.append(outcome.receipt)
            outcome.notes.extend(source.notes)
            return outcome

        with runtime:
            # Step 2, check turn: read the best match and explain it.
            session = session_id or _new_session()
            for attempt in range(1, retries + 2):
                if attempt > 1:
                    session = _new_session()
                check = turns.run(
                    runtime,
                    step="check",
                    attempt=attempt,
                    instructions=CHECK_INSTRUCTIONS,
                    message=message,
                    tool_names=check_tools,
                    session_id=session,
                )
                outcome.receipts.append(check.receipt)
                _use_check(outcome, check)
                why = retry_reason(check, outcome.candidates)
                if not why or attempt > retries:
                    break
                progress(f"{why}; retrying in a fresh session")

            # A small model sometimes closes in prose after reading. One nudge in the same
            # session, where what it read is still in context, asks for the six lines.
            if outcome.verdict is None and check.read_any and check.receipt.outcome == "ok" and not check.declined:
                progress("the agent answered in free text; asking it once for the six labeled lines")
                again = turns.run(
                    runtime,
                    step="check",
                    attempt=attempt + 1,
                    instructions=FORMAT_INSTRUCTIONS,
                    message=format_nudge(error_text, check.log.issue_texts),
                    tool_names=check_tools,
                    session_id=session,
                    seed=check.log,
                )
                outcome.receipts.append(again.receipt)
                if again.verdict is not None:
                    _use_check(outcome, again)

            # Step 3, draft turn, when nothing matched or the match is not confirmed:
            # same session, one write tool.
            if wants_draft(outcome.verdict, outcome.evidence):
                progress("no confirmed match; the agent drafts a report, and you approve the write")
                # After an unconfirmed match the check turn's summary describes that other
                # issue, not this error, so it stays out of the report.
                summary = "" if outcome.verdict.known else outcome.verdict.summary
                message = build_draft_message(error_text, summary)
                replies: list[str] = []
                for attempt in (1, 2):
                    draft = turns.run(
                        runtime,
                        step="draft",
                        attempt=attempt,
                        instructions=DRAFT_INSTRUCTIONS,
                        message=message,
                        tool_names=["save_report_draft"],
                        session_id=session,
                    )
                    outcome.receipts.append(draft.receipt)
                    outcome.drafted = True
                    outcome.drafts, outcome.declined = draft.drafts, draft.declined
                    replies.append(draft.reply)
                    # A small model sometimes writes the report as text instead of calling the
                    # tool. One nudge in the same session, where its text is still in context.
                    if draft.drafts or draft.declined or draft.receipt.outcome != "ok" or attempt == 2:
                        break
                    progress("the agent wrote the report as text; asking it once to call save_report_draft")
                    message = DRAFT_NUDGE
                outcome.draft_reply = "\n\n".join(reply for reply in replies if reply)
                if not outcome.drafts and not outcome.declined:
                    report = next((found for reply in reversed(replies) if (found := report_from_text(reply))), None)
                    if report is not None:
                        progress("the agent wrote the report in its reply; you approve saving that text")
                        saved = turns.save_text(*report)
                        outcome.receipts.append(saved.receipt)
                        outcome.drafts, outcome.declined = saved.drafts, saved.declined
                        outcome.saved_from_text = bool(saved.drafts)
        outcome.notes.extend(source.notes)
    return outcome
