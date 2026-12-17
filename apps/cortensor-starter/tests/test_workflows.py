"""The explain workflow: answer parsing, the checks, and the turn flow (no model).

The flow tests run the real workflow code against a scripted stand-in for OpenMinion's
runtime, so they cover the order of turns, retries, approvals and receipts in a second.
The echo test runs the real OpenMinion runtime on its echo provider.
"""

from __future__ import annotations

import dataclasses
import json
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest

from cortensor_starter import receipts, workflows
from cortensor_starter.issues import IssueDetail, IssueHit, error_lines
from cortensor_starter.paths import StarterPaths
from cortensor_starter.profiles import describe_profiles, write_config
from cortensor_starter.prompts import FORMAT_NUDGE_LEAD, Verdict
from cortensor_starter.tools import ToolLog
from cortensor_starter.workflows import (
    TurnResult,
    check_numbers,
    check_verdict,
    contradicted_flag,
    contradicting_statement,
    covers_error,
    describe_event,
    explain_error,
    is_runtime_stop,
    match_strength,
    mentioned_issues,
    parse_verdict,
    quoted_phrase,
    retry_reason,
    strip_agent_prefix,
    wants_draft,
    working_instead,
)

SESSION_ERROR = "ValueError: Session 'cli-run' belongs to target 'api-user', not 'cli-user'"
KEYLESS_ERROR = "RuntimeError: OpenAI provider selected but API key is missing (running agent 'local')"

# Stand-ins for two real issues: #603 quotes the session error; #717 is about rate limits.
ISSUE_603 = IssueDetail(
    603,
    "cli/daemon: in-process runs fail with a session-ownership ValueError after any daemon-routed turn",
    "open",
    "https://github.com/openminion/openminion/issues/603",
    ["bug"],
    "Every later in-process run fails:\n\nValueError: Session 'cli-run' belongs to target 'api-user', "
    "not 'cli-user'\n\nWorkaround: start a new session id.",
    "snapshot",
)
ISSUE_717 = IssueDetail(
    717,
    "Provider retry ignores Retry-After on 429, so a per-minute rate limit always ends the turn",
    "open",
    "https://github.com/openminion/openminion/issues/717",
    ["bug"],
    "The provider retries a 429 at once instead of waiting for Retry-After.",
    "snapshot",
)


def test_quoted_phrase_finds_the_error_inside_an_issue():
    phrase = quoted_phrase(SESSION_ERROR, ISSUE_603.body)
    assert phrase == "ValueError: Session 'cli-run' belongs to target 'api-user', not 'cli-user"
    assert covers_error(SESSION_ERROR, phrase)
    partial = quoted_phrase("RuntimeError: x belongs to target y in a new place", ISSUE_603.body)
    assert partial == "belongs to target" and not covers_error("RuntimeError: x belongs to target y", partial)
    assert quoted_phrase(KEYLESS_ERROR, ISSUE_717.title + "\n" + ISSUE_717.body) == ""
    # Filler runs do not count as evidence.
    assert quoted_phrase("it is not a bug", "this is not a problem") == ""


def test_match_strength_and_draft_rule():
    strong = Verdict(known=True, issue=603, confidence="high")
    weak = Verdict(known=True, issue=717, confidence="low")
    confident_guess = Verdict(known=True, issue=717, confidence="high")
    quoted_but_unsure = Verdict(known=True, issue=629, confidence="low")
    nothing = Verdict(known=False, confidence="medium")
    assert match_strength(strong, "belongs to target") == "strong"
    assert match_strength(strong, "") == "possible"
    assert match_strength(weak, "belongs to target") == "possible"
    assert match_strength(nothing, "") == "none"
    assert match_strength(None, "") == ""
    assert not wants_draft(strong, "belongs to target")
    assert wants_draft(nothing, "")
    assert wants_draft(weak, "")
    # The code decides, not the model's confidence: llama3.1:8b called #717 a match with high confidence.
    assert wants_draft(confident_guess, "")
    # An issue that repeats the error already reports it, so no duplicate draft.
    assert not wants_draft(quoted_but_unsure, "belongs to target")
    assert not wants_draft(None, "")


def test_error_lines_keep_the_quoted_error():
    body = "## Summary\nSomething odd.\n\n```\nTraceback (most recent call last):\n  ...\nValueError: Session 'x' belongs to target 'y'\n```\n"
    lines = error_lines(body)
    assert "ValueError: Session 'x' belongs to target 'y'" in lines
    assert "Something odd." not in lines


def test_strip_agent_prefix_only_drops_the_agent_name():
    assert strip_agent_prefix("local: Order A-104 is ready.", "local") == "Order A-104 is ready."
    assert strip_agent_prefix("Note: keep this", "local") == "Note: keep this"


def test_parse_verdict_reads_the_six_labeled_lines():
    text = (
        "**Known:** yes\n"
        "**Issue:** #603\n"
        "Confidence: High\n"
        "Summary: A daemon-routed turn left the session owned by api-user.\n"
        "Workaround: run `openminion run --reset-session`, or start a new session id\n"
        "  before the in-process run.\n"
        "Next step: Reset the session and rerun."
    )
    verdict = parse_verdict(text)
    assert verdict is not None
    assert verdict.known and verdict.issue == 603 and verdict.confidence == "high"
    assert verdict.workaround.endswith("before the in-process run.")
    assert verdict.next_step == "Reset the session and rerun."


def test_parse_verdict_treats_none_as_empty():
    verdict = parse_verdict("Known: no\nIssue: none\nConfidence: low\nSummary: s\nWorkaround: none\nNext step: n")
    assert verdict is not None and not verdict.known and verdict.issue is None and verdict.workaround == ""


def test_parse_verdict_drops_guesses_and_trailing_commentary():
    # Seen from llama3.1:8b on Dec 14: a "not specified" workaround followed by a guess, and a
    # closing paragraph after the six lines.
    text = (
        "Based on the results of the read_issue tool:\n\n"
        "* Known: yes\n* Issue: #603\n* Confidence: high\n* Summary: Routes disagree on ownership.\n"
        "* Workaround: Not specified in the issue, but it may be possible to update the CLI code.\n"
        "* Next step: Start a new session id.\n\n"
        "The developer should now investigate the CLI code."
    )
    verdict = parse_verdict(text)
    assert verdict is not None and verdict.issue == 603
    assert verdict.workaround == ""
    assert verdict.next_step == "Start a new session id."


def test_parse_verdict_still_accepts_json():
    text = 'Here is my answer:\n{"known": true, "issue": 603, "confidence": "high", "summary": "s"}\nThanks.'
    verdict = parse_verdict(text)
    assert verdict is not None and verdict.issue == 603 and verdict.known


def test_parse_verdict_rejects_non_answers():
    from cortensor_starter.prompts import ANSWER_FORMAT

    assert parse_verdict("I couldn't provide a grounded current general answer.") is None
    assert parse_verdict('{"issue": 603}') is None  # "known" is required
    assert parse_verdict("Summary: something\nIssue: #603") is None
    assert parse_verdict(ANSWER_FORMAT) is None  # the template echoed back is not an answer
    assert parse_verdict("Known: maybe\nIssue: #603") is None


def test_runtime_stop_messages_are_not_answers():
    assert is_runtime_stop("[act] closure judgment unavailable; turn marked unverified and stopped.")
    assert is_runtime_stop("[act] repeated identical tool calls detected without reaching a final answer.")
    assert not is_runtime_stop("Known: yes\nIssue: #603")


def test_progress_events_become_short_lines():
    phase = SimpleNamespace(label="Executing step...", status_key="executing")
    assert describe_event(phase) == "Executing step..."
    started = {"kind": "tool_started", "tool_name": "read_issue", "args": {"number": 603}}
    assert describe_event(started) == "calls read_issue(number='603')"
    draft = {"kind": "tool_started", "tool_name": "save_report_draft", "args": {"title": "t", "body": "long"}}
    assert "body" not in describe_event(draft)
    assert describe_event({"kind": "tool_completed", "tool_name": "read_issue"}) == "read_issue returned"
    assert describe_event({"kind": "other"}) is None


def test_free_text_answers_are_checked_too():
    candidates = [IssueHit(603, "session ownership", "open", "u")]
    assert mentioned_issues("Looks like #603, not #42 or issue 7.") == [42, 603]
    warnings = check_numbers(mentioned_issues("Same as #603 and #4242."), candidates, ToolLog())
    assert len(warnings) == 1 and "#4242" in warnings[0]


def test_an_issue_number_no_tool_returned_is_flagged():
    candidates = [IssueHit(603, "session ownership", "open", "u")]
    log = ToolLog()
    log.add("read_issue", number=603, found=True, source="live")
    assert check_verdict(Verdict(known=True, issue=603, confidence="high"), candidates, log) == []

    invented = check_verdict(Verdict(known=True, issue=999, confidence="high"), candidates, log)
    assert invented and "unverified" in invented[0]

    unread = check_verdict(Verdict(known=True, issue=603), candidates, ToolLog())
    assert unread and "did not read #603" in unread[0]

    guessed = check_verdict(Verdict(known=False), candidates, ToolLog())
    assert guessed and "without reading any issue" in guessed[0]

    searched = ToolLog()
    searched.add("search_known_issues", query="q", hits=[777], source="live")
    searched.add("read_issue", number=777, found=True, source="live")
    assert check_verdict(Verdict(known=True, issue=777), candidates, searched) == []


def test_retry_rule():
    candidates = [IssueHit(603, "session ownership", "open", "u")]

    def turn(outcome: str, read_any: bool) -> TurnResult:
        return TurnResult(receipt=receipts.Receipt("explain", "local", "m", outcome), read_any=read_any)

    assert "stopped the turn" in retry_reason(turn("turn_failed", False), candidates)
    assert "without reading" in retry_reason(turn("ok", False), candidates)
    assert retry_reason(turn("ok", True), candidates) == ""
    assert retry_reason(turn("provider_error", False), candidates) == ""  # not retried
    assert retry_reason(turn("ok", False), []) == ""  # nothing to read


# ------------------------------------------------------------------ flow, scripted runtime


class ScriptedRuntime:
    """Stands in for StarterRuntime: each run_stream call plays the next scripted turn."""

    def __init__(self, script):
        self.script = list(script)
        self.agents: list[dict] = []
        self.messages: list[str] = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def agent(self, **kwargs):
        tools = {tool.__name__: tool for tool in kwargs["tools"]}
        self.agents.append({"tools": sorted(tools), "session_id": kwargs["session_id"]})
        if "model" in kwargs:
            self.agents[-1]["model"] = kwargs["model"]
        runtime = self

        class Agent:
            def run_stream(self, message, on_delta, approval_callback, timeout_seconds):
                runtime.messages.append(message)
                play = runtime.script.pop(0)
                text = play(tools, on_delta, approval_callback)
                return SimpleNamespace(
                    text=text,
                    run_state="completed",
                    run_id="run-test",
                    session_id=kwargs["session_id"],
                    stats={"llm_calls": 3, "tool_calls": 1, "input_tokens": 1000, "output_tokens": 50},
                    metadata={"provider": "scripted", "llm_call_counts_by_purpose": {"act": 2, "judge": 1}},
                )

        return Agent()


def read_then_answer(number: int, answer: str):
    def play(tools, on_delta, approval_callback):
        on_delta({"kind": "tool_started", "tool_name": "read_issue", "args": {"number": number}})
        tools["read_issue"](number)
        on_delta({"kind": "tool_completed", "tool_name": "read_issue"})
        return answer

    return play


def answer_only(answer: str):
    return lambda tools, on_delta, approval_callback: answer


def draft(title: str, body: str):
    def play(tools, on_delta, approval_callback):
        if not approval_callback("save_report_draft", {"title": title, "body": body}, "approval-1"):
            return "Confirmation denied. The action was not run."
        tools["save_report_draft"](title=title, body=body)
        return f"Draft: {title}"

    return play


NOT_KNOWN = (
    "Known: no\nIssue: none\nConfidence: medium\n"
    "Summary: A key-less default agent stops the runtime from starting.\nWorkaround: none\n"
    "Next step: File a report."
)
KNOWN_603 = (
    "Known: yes\nIssue: #603\nConfidence: high\nSummary: A daemon-routed turn owns the session.\n"
    "Workaround: start a new session id.\nNext step: Rerun with a new session."
)


@pytest.fixture
def offline_project(project: StarterPaths) -> StarterPaths:
    write_config(project, describe_profiles({}, local_model=None), {}, force=False)
    return project


class FakeIssues:
    """Stands in for IssueSource so the flow tests do not depend on the bundled snapshot."""

    details = {603: ISSUE_603, 717: ISSUE_717}

    def __init__(self, client, data_dir, mode="live"):
        self.last_source = "snapshot"
        self.notes: list[str] = []

    def search(self, query: str, limit: int = 5) -> list[IssueHit]:
        number = 603 if "Session" in query else 717
        detail = self.details[number]
        return [IssueHit(detail.number, detail.title, detail.state, detail.url, detail.labels)]

    def get(self, number: int):
        return self.details.get(number)


def run_scripted(monkeypatch, paths: StarterPaths, script, error: str, approve=lambda name, args: True, **kwargs):
    runtime = ScriptedRuntime(script)
    monkeypatch.setattr(workflows, "StarterRuntime", lambda _paths: runtime)
    monkeypatch.setattr(workflows, "IssueSource", FakeIssues)
    lines: list[str] = []
    outcome = explain_error(
        error,
        paths=paths,
        profile="offline",
        approve=approve,
        issue_mode="offline",
        on_progress=lambda seconds, line: lines.append(line),
        **kwargs,
    )
    return outcome, runtime, lines


def gateway_timeout(tools, on_delta, approval_callback):
    """What OpenMinion did on Portal on Dec 15: the gateway logs the turn's ids, then the
    brain's ProviderError carries only the provider's gateway id."""
    from openminion import ProviderError

    logger = logging.getLogger("openminion.gateway.offline")
    level = logger.level
    logger.setLevel(logging.WARNING)
    try:
        logger.warning(
            "gateway turn failed channel=%s target=%s session_id=%s run_id=%s request_id=%s error=%s",
            "console", "api-user", "explain-0123456789ab", "run-failed-1", "req-failed-1", "timeout",
        )
    finally:
        logger.setLevel(level)
    raise ProviderError(
        "TIMEOUT: The configured model provider timed out before it could return a decision "
        "(openai timeout: Router pool timed out.). Please retry. "
        "Provider request ID: gw-17056169-b27d-4b28-9739-b6a50dd0a9c5.",
        code="TIMEOUT",
        details={"request_id": "gw-17056169-b27d-4b28-9739-b6a50dd0a9c5", "reason_code": "provider_timeout"},
    )


def test_a_provider_failure_keeps_openminions_ids_and_the_gateway_id(monkeypatch, offline_project: StarterPaths):
    error = "ValueError: Session 'cli-run' belongs to target 'api-user', not 'cli-user'"
    outcome, _runtime, _lines = run_scripted(monkeypatch, offline_project, [gateway_timeout], error)
    receipt = outcome.receipt
    assert receipt.outcome == "provider_error"
    assert receipt.provider_request_id == "gw-17056169-b27d-4b28-9739-b6a50dd0a9c5"
    assert (receipt.run_id, receipt.request_id) == ("run-failed-1", "req-failed-1")
    assert not logging.getLogger("openminion.gateway").handlers  # the listener is gone after the turn


def test_a_model_override_reaches_the_agent_and_the_receipt(monkeypatch, offline_project: StarterPaths):
    outcome, runtime, _ = run_scripted(
        monkeypatch, offline_project, [read_then_answer(603, KNOWN_603)], SESSION_ERROR, model_override="gemma4"
    )
    assert runtime.agents[0]["model"] == "gemma4"
    assert receipts.load(offline_project.receipts)[0]["model"] == "gemma4"
    # Without one, the agent gets no model argument and uses the profile's configured model.
    _, runtime, _ = run_scripted(monkeypatch, offline_project, [read_then_answer(603, KNOWN_603)], SESSION_ERROR)
    assert "model" not in runtime.agents[0]


RESULTS_603 = (
    "| `run --session cli-run --reset-session` | rc=1, same `ValueError` (reset does not bypass the ownership check) |\n"
    "| `run --session <new-id>` | rc=0, creates `<new-id>` as `cli-user` |\n"
    "`--reset-session` cannot recover it; only a different session id works."
)


def test_a_workaround_the_issue_shows_failing_is_caught():
    # What llama3.1:8b answered for #603 on 2026-12-14.
    wrong = "Use `openminion run --session cli-run --reset-session`"
    flag, failing = contradicted_flag(wrong, RESULTS_603)
    assert flag == "--reset-session" and "rc=1" in failing
    # The sibling row that works comes from the issue too, never from the model.
    assert working_instead(flag, failing, RESULTS_603).startswith("| `run --session <new-id>` | rc=0")
    # The workaround the table shows working is not flagged, and neither is one with no flag.
    assert contradicting_statement("Use `openminion run --session my-new-id`", RESULTS_603) == ""
    assert contradicting_statement("start a new session id", RESULTS_603) == ""
    # A flag the issue reports both failing and working is left to the reader.
    mixed = "`--reset-session` fails on 0.1.25.\n`--reset-session` works on 0.1.26."
    assert contradicting_statement("use --reset-session", mixed) == ""


def test_a_contradicted_workaround_is_reported_with_the_issues_own_line(monkeypatch, offline_project: StarterPaths):
    with_table = dataclasses.replace(ISSUE_603, body=ISSUE_603.body + "\n\n" + RESULTS_603)
    monkeypatch.setattr(FakeIssues, "details", {603: with_table, 717: ISSUE_717})
    answer = KNOWN_603.replace("start a new session id.", "Run `openminion run --session cli-run --reset-session`.")
    outcome, _, _ = run_scripted(monkeypatch, offline_project, [read_then_answer(603, answer)], SESSION_ERROR)
    assert outcome.match == "strong"
    assert "rc=1" in outcome.workaround_conflict
    assert (outcome.conflict_flag, outcome.conflict_issue) == ("--reset-session", 603)
    assert "<new-id>" in outcome.working_instead


def test_receipts_count_the_tool_calls_the_tools_saw(monkeypatch, offline_project: StarterPaths):
    def read_twice(tools, on_delta, approval_callback):
        tools["read_issue"](717)
        tools["read_issue"](603)
        return KNOWN_603

    run_scripted(monkeypatch, offline_project, [read_twice], SESSION_ERROR)
    row = receipts.load(offline_project.receipts)[0]
    # The scripted runtime reports 1, as OpenMinion did for a real turn that read twice.
    assert (row["tool_calls"], row["runtime_tool_calls"]) == (2, 1)


def test_known_error_is_one_check_turn(monkeypatch, offline_project: StarterPaths):
    outcome, runtime, lines = run_scripted(monkeypatch, offline_project, [read_then_answer(603, KNOWN_603)], SESSION_ERROR)
    assert outcome.verdict is not None and outcome.verdict.known and outcome.verdict.issue == 603
    assert outcome.match == "strong" and covers_error(SESSION_ERROR, outcome.evidence)
    assert outcome.warnings == [] and not outcome.drafted and outcome.workaround_conflict == ""
    assert [agent["tools"] for agent in runtime.agents] == [["read_issue"]]
    rows = receipts.load(offline_project.receipts)
    assert [(row["step"], row["attempt"], row["grounded"], row["match"]) for row in rows] == [
        ("check", 1, True, "strong")
    ]
    assert rows[0]["calls_by_purpose"] == {"act": 2, "judge": 1}
    assert "calls read_issue(number='603')" in lines


def test_a_weak_guess_is_a_possible_match_and_still_gets_a_draft(monkeypatch, offline_project: StarterPaths):
    guess = (
        "Known: yes\nIssue: #717\nConfidence: low\nSummary: The provider fails.\nWorkaround: none\n"
        "Next step: Read #717."
    )
    script = [read_then_answer(717, guess), draft("Key-less default agent stops startup", "Summary: it fails.")]
    outcome, runtime, _ = run_scripted(monkeypatch, offline_project, script, KEYLESS_ERROR)
    assert outcome.match == "possible" and outcome.evidence == ""
    assert outcome.drafted and len(outcome.drafts) == 1
    assert [agent["tools"] for agent in runtime.agents] == [["read_issue"], ["save_report_draft"]]
    # The guess's summary describes #717, not this error, so the draft turn never sees it.
    assert "The provider fails." not in runtime.messages[1]
    assert receipts.load(offline_project.receipts)[0]["match"] == "possible"


def test_no_match_drafts_in_the_same_session_after_approval(monkeypatch, offline_project: StarterPaths):
    script = [read_then_answer(717, NOT_KNOWN), draft("Key-less default agent stops startup", "Summary: it fails.")]
    outcome, runtime, _ = run_scripted(monkeypatch, offline_project, script, KEYLESS_ERROR)
    assert outcome.verdict is not None and not outcome.verdict.known
    assert outcome.drafted and len(outcome.drafts) == 1 and not outcome.declined
    assert [agent["tools"] for agent in runtime.agents] == [["read_issue"], ["save_report_draft"]]
    assert runtime.agents[0]["session_id"] == runtime.agents[1]["session_id"]
    text = Path(outcome.drafts[0]).read_text(encoding="utf-8")
    assert "added by Cortensor Starter, not by the model" in text and KEYLESS_ERROR in text
    rows = receipts.load(offline_project.receipts)
    assert [row["step"] for row in rows] == ["check", "draft"]
    assert rows[1]["approvals"][0]["approved"] is True and rows[1]["grounded"] is True


# Seen from llama3.1:8b on Dec 14: the draft turn answered with the report as text, no tool call.
REPORT_AS_TEXT = (
    "Here's a draft of the bug report:\n\n**Summary**\nMissing API key for OpenAI provider on local agent.\n\n"
    "**Steps to reproduce**\n1. Run agent 'local'.\n2. Use the OpenAI provider without an API key.\n\n"
    "**Expected**\nThe agent asks for the key.\n\n**Actual**\n" + KEYLESS_ERROR + "\n\n"
    "Draft title: Missing API key for OpenAI provider on local agent."
)


def test_report_from_text_reads_a_report_written_as_an_answer():
    report = workflows.report_from_text(REPORT_AS_TEXT)
    assert report is not None
    title, body = report
    assert title == "Missing API key for OpenAI provider on local agent"
    assert body.startswith("**Summary**") and "Draft title" not in body and KEYLESS_ERROR in body
    # Without a title line, the summary's first line is the title.
    untitled = "Summary: Startup fails without a key.\nSteps to reproduce: run it.\nActual: it fails."
    assert workflows.report_from_text(untitled) == ("Startup fails without a key", untitled)
    # Ordinary answers are not reports.
    assert workflows.report_from_text(NOT_KNOWN) is None
    assert workflows.report_from_text("Draft: Key-less default agent stops startup") is None


def test_a_report_written_as_text_gets_one_nudge(monkeypatch, offline_project: StarterPaths):
    script = [read_then_answer(717, NOT_KNOWN), answer_only(REPORT_AS_TEXT), draft("Missing API key", "Summary: s.")]
    outcome, runtime, lines = run_scripted(monkeypatch, offline_project, script, KEYLESS_ERROR)
    assert len(outcome.drafts) == 1 and not outcome.saved_from_text
    assert runtime.messages[2] == workflows.DRAFT_NUDGE
    assert runtime.agents[1]["session_id"] == runtime.agents[2]["session_id"]
    assert any("asking it once to call save_report_draft" in line for line in lines)
    rows = receipts.load(offline_project.receipts)
    assert [(row["step"], row["attempt"]) for row in rows] == [("check", 1), ("draft", 1), ("draft", 2)]


def test_a_report_left_as_text_is_saved_only_after_approval(monkeypatch, offline_project: StarterPaths):
    script = [read_then_answer(717, NOT_KNOWN), answer_only(REPORT_AS_TEXT), answer_only("I wrote the report above.")]
    asked: list[dict] = []
    approve = lambda name, args: asked.append(args) or True  # noqa: E731
    outcome, _, lines = run_scripted(monkeypatch, offline_project, script, KEYLESS_ERROR, approve=approve)
    assert outcome.saved_from_text and len(outcome.drafts) == 1
    assert asked and asked[0]["title"] == "Missing API key for OpenAI provider on local agent"
    text = Path(outcome.drafts[0]).read_text(encoding="utf-8")
    assert text.startswith("# Missing API key for OpenAI provider on local agent")
    assert "added by Cortensor Starter, not by the model" in text
    assert any("you approve saving that text" in line for line in lines)
    rows = receipts.load(offline_project.receipts)
    assert [row["step"] for row in rows] == ["check", "draft", "draft", "draft-save"]
    assert rows[3]["llm_calls"] == 0 and rows[3]["approvals"][0]["approved"] is True and rows[3]["grounded"]


def test_a_declined_text_report_saves_nothing(monkeypatch, offline_project: StarterPaths):
    script = [read_then_answer(717, NOT_KNOWN), answer_only(REPORT_AS_TEXT), answer_only(REPORT_AS_TEXT)]
    outcome, _, _ = run_scripted(monkeypatch, offline_project, script, KEYLESS_ERROR, approve=lambda n, a: False)
    assert outcome.declined and outcome.drafts == [] and not outcome.saved_from_text
    assert not offline_project.drafts.exists() or not any(offline_project.drafts.iterdir())
    assert receipts.load(offline_project.receipts)[-1]["approvals"][0]["approved"] is False


def test_a_declined_draft_saves_nothing(monkeypatch, offline_project: StarterPaths):
    script = [read_then_answer(717, NOT_KNOWN), draft("t", "b")]
    outcome, _, _ = run_scripted(monkeypatch, offline_project, script, KEYLESS_ERROR, approve=lambda n, a: False)
    assert outcome.declined and outcome.drafts == []
    assert not (offline_project.drafts).exists() or not any(offline_project.drafts.iterdir())


def test_an_unread_answer_is_retried_once_in_a_fresh_session(monkeypatch, offline_project: StarterPaths):
    script = [answer_only(KNOWN_603), read_then_answer(603, KNOWN_603)]
    outcome, runtime, lines = run_scripted(monkeypatch, offline_project, script, SESSION_ERROR)
    assert outcome.receipt.attempt == 2 and outcome.warnings == []
    assert runtime.agents[0]["session_id"] != runtime.agents[1]["session_id"]
    assert any("answered without reading an issue; retrying" in line for line in lines)
    rows = receipts.load(offline_project.receipts)
    assert [(row["attempt"], row["grounded"]) for row in rows] == [(1, False), (2, True)]


def test_a_free_text_answer_counts_only_when_evidence_confirms_it(monkeypatch, offline_project: StarterPaths):
    # Seen from llama3.1:8b on Dec 14: the closure judge closed the turn in prose.
    prose = "The issue is resolved by looking into the maintainer's investigation on GitHub issue #603."
    outcome, _, _ = run_scripted(monkeypatch, offline_project, [read_then_answer(603, prose)], SESSION_ERROR)
    assert outcome.recovered and outcome.verdict is not None and outcome.verdict.issue == 603
    assert outcome.match == "strong" and not outcome.drafted
    assert receipts.load(offline_project.receipts)[0]["structured_output"] == "recovered"

    # Prose naming an issue that does not repeat the error stays free text, after one nudge.
    unrelated = "This looks like #717, the provider retry issue."
    script = [read_then_answer(717, unrelated), answer_only(unrelated)]
    outcome, runtime, _ = run_scripted(monkeypatch, offline_project, script, KEYLESS_ERROR)
    assert not outcome.recovered and outcome.verdict is None and outcome.reply == unrelated
    assert runtime.messages[1].startswith(FORMAT_NUDGE_LEAD)


# What llama3.1:8b answered in the fresh-clone demo on Dec 14: no issue number, both flags.
MIXED_PROSE = (
    "The issue is resolved by creating a new session with `--session <new-id>` or using "
    "`openminion run --json 'hi' --reset-session` to reset the session."
)


def test_prose_after_reading_gets_one_nudge_for_the_six_lines(monkeypatch, offline_project: StarterPaths):
    script = [read_then_answer(603, MIXED_PROSE), answer_only(KNOWN_603)]
    outcome, runtime, lines = run_scripted(monkeypatch, offline_project, script, SESSION_ERROR)
    # The nudge restates the error and names what was read: told only "use the issues you
    # already read", llama3.1:8b called read_issue on #1, #2 and #3 (Dec 16).
    nudge = runtime.messages[1]
    assert nudge.startswith(FORMAT_NUDGE_LEAD) and SESSION_ERROR in nudge
    assert f"#603: {ISSUE_603.title}" in nudge and "without calling any tool" in nudge
    assert runtime.agents[0]["session_id"] == runtime.agents[1]["session_id"]  # same session
    assert outcome.verdict is not None and outcome.match == "strong"
    rows = receipts.load(offline_project.receipts)
    assert [(row["step"], row["attempt"], len(row["tools_used"]), row["match"]) for row in rows] == [
        ("check", 1, 1, ""),  # prose: no verdict to match
        ("check", 2, 0, "strong"),  # no new read: the evidence comes from the turn before
    ]
    assert rows[1]["grounded"]
    assert "the agent answered in free text; asking it once for the six labeled lines" in lines


def test_prose_that_stays_prose_is_checked_against_what_was_read(monkeypatch, offline_project: StarterPaths):
    with_table = dataclasses.replace(ISSUE_603, body=ISSUE_603.body + "\n\n" + RESULTS_603)
    monkeypatch.setattr(FakeIssues, "details", {603: with_table, 717: ISSUE_717})
    script = [read_then_answer(603, MIXED_PROSE), answer_only(MIXED_PROSE)]
    outcome, _, _ = run_scripted(monkeypatch, offline_project, script, SESSION_ERROR)
    assert outcome.verdict is None
    assert (outcome.conflict_flag, outcome.conflict_issue) == ("--reset-session", 603)
    assert "rc=1" in outcome.workaround_conflict and "rc=0" in outcome.working_instead


# What llama3.1:8b answered while the demo was recorded on Dec 16: #603's working workaround,
# then a next step with the flag #603's own results table shows failing.
DEMO_603 = (
    "Known: yes\nIssue: #603\nConfidence: high\n"
    "Summary: The daemon and in-process routes disagree about who owns the session id `cli-run`.\n"
    "Workaround: Run with a different session id using `--session <new-id>`.\n"
    "Next step: Try resetting the default session with `openminion run --reset-session`."
)


def test_a_next_step_the_issue_shows_failing_is_caught(monkeypatch, offline_project: StarterPaths):
    with_table = dataclasses.replace(ISSUE_603, body=ISSUE_603.body + "\n\n" + RESULTS_603)
    monkeypatch.setattr(FakeIssues, "details", {603: with_table, 717: ISSUE_717})
    outcome, _, _ = run_scripted(monkeypatch, offline_project, [read_then_answer(603, DEMO_603)], SESSION_ERROR)
    assert outcome.verdict is not None and outcome.verdict.issue == 603 and outcome.match == "strong"
    assert (outcome.conflict_flag, outcome.conflict_issue, outcome.conflict_in) == ("--reset-session", 603, "next step")
    assert "rc=1" in outcome.workaround_conflict and "rc=0" in outcome.working_instead


def test_a_runtime_stop_is_not_shown_as_an_answer(monkeypatch, offline_project: StarterPaths):
    stop = "[act] closure judgment unavailable; turn marked unverified and stopped."
    script = [read_then_answer(603, stop), read_then_answer(603, stop)]
    outcome, _, _ = run_scripted(monkeypatch, offline_project, script, SESSION_ERROR)
    assert outcome.verdict is None and outcome.reply == ""
    assert outcome.receipt.outcome == "turn_failed" and "closure judgment" in outcome.receipt.error
    assert len(receipts.load(offline_project.receipts)) == 2


# ------------------------------------------------------------------ real runtime, echo provider


def test_explain_runs_end_to_end_on_the_echo_provider(offline_project: StarterPaths):
    shown: list[int] = []
    outcome = explain_error(
        SESSION_ERROR,
        paths=offline_project,
        profile="offline",
        approve=lambda name, args: False,
        issue_mode="offline",
        on_candidates=lambda hits, source: shown.extend(hit.number for hit in hits),
        retries=0,
    )
    # The search runs before any model and is shown at once.
    assert 603 in shown
    assert outcome.candidate_source == "snapshot"
    # Echo cannot answer in the agreed format; the candidates still stand.
    assert outcome.verdict is None and not outcome.drafted
    # Every run leaves a receipt, even one that produced nothing useful.
    rows = receipts.load(offline_project.receipts)
    assert len(rows) == 1
    assert rows[0]["profile"] == "offline" and rows[0]["command"] == "explain" and rows[0]["step"] == "check"
    assert rows[0]["structured_output"] in {"invalid", "n/a"}
    assert json.dumps(rows[0])  # serializable
    assert not outcome.drafts  # nothing is written without approval
