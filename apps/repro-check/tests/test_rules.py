"""Tests for the rules the application owns. No model and no network."""

from __future__ import annotations

import io
import json
import logging
import sys
import pathlib
import urllib.error
import urllib.parse

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
logging.disable(logging.INFO)

import repro_check as rc  # noqa: E402


def call(tool_obj, **kwargs):
    """Call the Python function behind an @tool object."""

    for name in ("__wrapped__", "fn", "func", "function", "handler", "callable"):
        inner = getattr(tool_obj, name, None)
        if callable(inner):
            return inner(**kwargs)
    return tool_obj(**kwargs)


DRAFT = """# Crash on start

OpenMinion 0.1.25, Windows 11.

## Steps

1. Run `openminion doctor --check-turn`.

## Expected

The command should exit with code 0.

## Actual

It exits with code 1 and prints `status=fail`.
"""

FULL = dict(
    steps_passage="Run openminion doctor --check-turn.",
    expected_passage="The command should exit with code 0.",
    actual_passage="It exits with code 1",
    evidence_passage="status=fail",
    version_passage="OpenMinion 0.1.25, Windows 11.",
)
ALL_OK = {name: True for name in rc.CHECKS}


def checks(**overrides):
    return {**ALL_OK, **overrides}


def verdict(**overrides) -> rc.Verdict:
    base = dict(
        **FULL,
        missing=[],
        possible_duplicates=[],
        verdict="ready",
        next_step="File it.",
    )
    base.update(overrides)
    return rc.Verdict(**base)


SEEN = {719: {"title": "An invalid optional task_update", "state": "open", "url": "https://example.test/719"}}


@pytest.fixture(autouse=True)
def fresh_state():
    rc._state.update(repo="openminion/openminion", calls=[], seen={}, verdict=None, verdict_error=None,
                     fallback=False)
    yield


def test_duplicate_the_search_returned_is_kept():
    v = verdict(verdict="likely_duplicate", possible_duplicates=[rc.Duplicate(number=719, why="same")])
    final, confirmed, dropped = rc.settle(v, SEEN, ALL_OK)
    assert final == "likely_duplicate"
    assert [d["number"] for d in confirmed] == [719]
    assert confirmed[0]["url"] == "https://example.test/719"
    assert dropped == []


def test_issue_number_the_search_never_returned_is_dropped():
    v = verdict(verdict="likely_duplicate", possible_duplicates=[rc.Duplicate(number=4242, why="made up")])
    final, confirmed, dropped = rc.settle(v, SEEN, ALL_OK)
    assert confirmed == []
    assert dropped == [4242]
    assert final == "ready"


def test_unconfirmed_duplicate_with_gaps_becomes_needs_work():
    v = verdict(
        verdict="likely_duplicate",
        missing=["expected behaviour"],
        possible_duplicates=[rc.Duplicate(number=4242, why="made up")],
    )
    assert rc.settle(v, SEEN, checks(expected=False))[0] == "needs_work"


def test_ready_with_a_confirmed_duplicate_becomes_likely_duplicate():
    v = verdict(possible_duplicates=[rc.Duplicate(number=719, why="related")])
    assert rc.settle(v, SEEN, ALL_OK)[0] == "likely_duplicate"
    assert rc.settle(v, SEEN, checks(evidence=False))[0] == "likely_duplicate"


def test_ready_with_only_an_unconfirmed_duplicate_stays_ready():
    v = verdict(possible_duplicates=[rc.Duplicate(number=4242, why="made up")])
    assert rc.settle(v, SEEN, ALL_OK)[0] == "ready"


def test_ready_with_a_failed_core_check_becomes_needs_work():
    assert rc.settle(verdict(), SEEN, checks(evidence=False))[0] == "needs_work"


def test_missing_version_alone_does_not_block_ready():
    assert rc.settle(verdict(), SEEN, checks(version=False))[0] == "ready"


def test_quotes_found_in_the_draft_pass_ignoring_case_whitespace_and_markdown():
    result, unverified = rc.verify_quotes(verdict(steps_passage="run   `OPENMINION doctor --check-turn`."), DRAFT)
    assert result == ALL_OK
    assert unverified == []


def test_an_empty_quote_fails_the_check_without_being_reported_as_unverified():
    result, unverified = rc.verify_quotes(verdict(expected_passage=""), DRAFT)
    assert result["expected"] is False
    assert unverified == []


def test_a_quote_that_is_not_in_the_draft_fails_and_is_reported():
    result, unverified = rc.verify_quotes(verdict(expected_passage="It should retry with backoff."), DRAFT)
    assert result["expected"] is False
    assert unverified == ["expected"]


def test_a_line_break_sent_as_backslash_n_is_treated_as_whitespace():
    passage = "## Steps" + chr(92) + "n" + chr(92) + "n1. Run openminion doctor --check-turn."
    result, unverified = rc.verify_quotes(verdict(steps_passage=passage), DRAFT)
    assert result["steps"] is True
    assert unverified == []


def test_the_same_passage_does_not_prove_two_items():
    same = "Run openminion doctor --check-turn."
    result, unverified = rc.verify_quotes(verdict(steps_passage=same, expected_passage=same), DRAFT)
    assert result["steps"] is True
    assert result["expected"] is False
    assert unverified == ["expected"]


def test_a_quote_shorter_than_the_minimum_fails():
    result, _ = rc.verify_quotes(verdict(evidence_passage="fail"), DRAFT)
    assert result["evidence"] is False


def test_an_elided_quote_passes_only_if_every_part_is_in_the_draft():
    ok, _ = rc.verify_quotes(verdict(actual_passage="It exits with code 1 ... prints status=fail"), DRAFT)
    bad, _ = rc.verify_quotes(verdict(actual_passage="It exits with code 1 ... and deletes the config"), DRAFT)
    assert ok["actual"] is True
    assert bad["actual"] is False


EMPTY_SECTIONS = """# Crash on start

OpenMinion 0.1.25, Windows 11.

## Steps

1. Run `openminion doctor --check-turn`.

## Expected

## Actual

It exits with code 1 and prints status=fail.

## Evidence
"""


def test_a_section_heading_alone_does_not_prove_the_item():
    headings = verdict(expected_passage="## Expected", evidence_passage="## Evidence")
    result, unverified = rc.verify_quotes(headings, EMPTY_SECTIONS)
    assert result["expected"] is False
    assert result["evidence"] is False
    assert unverified == ["expected", "evidence"]
    assert rc.settle(headings, {}, result)[0] == "needs_work"


def test_the_parts_of_an_elided_quote_must_be_in_the_order_of_the_draft():
    swapped = verdict(actual_passage="prints status=fail ... It exits with code 1")
    result, unverified = rc.verify_quotes(swapped, DRAFT)
    assert result["actual"] is False
    assert unverified == ["actual"]


def test_a_missing_configuration_is_two_lines_and_exit_code_5(monkeypatch, capsys):
    draft = pathlib.Path(__file__).resolve().parents[1] / "samples" / "report1.md"

    def no_config(*args, **kwargs):
        raise rc.ConfigManagerError("config file not found: .openminion/agents.json")

    monkeypatch.setattr(rc, "check", no_config)
    monkeypatch.setattr(sys, "argv", ["repro_check.py", str(draft)])
    assert rc.main() == 5
    out = capsys.readouterr().out
    assert out.startswith("no OpenMinion configuration: config file not found")
    assert "openminion setup" in out


def submit(**overrides):
    args = dict(
        **FULL,
        missing=[],
        duplicate_numbers=[],
        duplicate_reasons=[],
        verdict="ready",
        next_step="File it.",
    )
    args.update(overrides)
    return call(rc.submit_verdict, **args)


TWO_EMPTY_SEARCHES = [{"query": "a b", "hits": 0}, {"query": "c d", "hits": 0}]


def test_submit_verdict_is_rejected_until_a_second_search_when_nothing_was_found():
    rc._state["calls"] = TWO_EMPTY_SEARCHES[:1]
    assert submit().startswith("rejected: the issue search has found nothing yet")
    assert rc._state["verdict"] is None
    rc._state["calls"] = list(TWO_EMPTY_SEARCHES)
    assert submit() == "verdict recorded"


def test_submit_verdict_is_accepted_after_one_search_that_found_something():
    rc._state["calls"] = [{"query": "a b", "hits": 1}]
    rc._state["seen"] = dict(SEEN)
    assert submit() == "verdict recorded"


def test_the_search_rule_does_not_apply_in_the_fallback_turn():
    rc._state["fallback"] = True
    assert submit() == "verdict recorded"


def test_submit_verdict_records_a_valid_verdict():
    rc._state["calls"] = list(TWO_EMPTY_SEARCHES)
    assert submit(verdict=" Needs_Work ", missing=["steps"]) == "verdict recorded"
    assert rc._state["verdict"].verdict == "needs_work"


def test_submit_verdict_drops_a_missing_item_that_only_says_none():
    rc._state["calls"] = list(TWO_EMPTY_SEARCHES)
    assert submit(verdict="ready", missing=["None", " n/a ", "", "the version"]) == "verdict recorded"
    assert rc._state["verdict"].missing == ["the version"]


def test_submit_verdict_rejects_an_unknown_verdict_value():
    rc._state["calls"] = list(TWO_EMPTY_SEARCHES)
    reply = submit(verdict="maybe")
    assert reply.startswith("rejected")
    assert rc._state["verdict"] is None
    assert rc._state["verdict_error"]


def test_submit_verdict_pairs_numbers_with_reasons_and_tolerates_missing_reasons():
    rc._state["calls"] = list(TWO_EMPTY_SEARCHES)
    submit(verdict="likely_duplicate", duplicate_numbers=[719, 895], duplicate_reasons=["same cause"])
    dups = rc._state["verdict"].possible_duplicates
    assert [(d.number, d.why) for d in dups] == [(719, "same cause"), (895, "")]


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_search_issues_records_hits_and_sends_no_credentials(monkeypatch):
    captured = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["headers"] = {k.lower(): v for k, v in request.header_items()}
        payload = {"items": [{"number": 719, "title": "T", "state": "open", "html_url": "u"}]}
        return FakeResponse(json.dumps(payload).encode())

    monkeypatch.setattr(rc.urllib.request, "urlopen", fake_urlopen)
    out = call(rc.search_issues, query='task_update "objective" start; rm -rf')
    assert out == "#719 [open] T"
    assert 719 in rc._state["seen"]
    assert "authorization" not in captured["headers"]
    assert "repo%3Aopenminion/openminion" in captured["url"] or "repo%3Aopenminion%2Fopenminion" in captured["url"]
    assert "%22" not in captured["url"] and "%3B" not in captured["url"]


def test_search_issues_stops_at_the_budget(monkeypatch):
    def fake_urlopen(request, timeout):
        return FakeResponse(b'{"items": []}')

    monkeypatch.setattr(rc.urllib.request, "urlopen", fake_urlopen)
    for _ in range(rc.MAX_SEARCHES):
        assert call(rc.search_issues, query="a b") == "no matching issues"
    assert "budget" in call(rc.search_issues, query="a b")
    assert len(rc._state["calls"]) == rc.MAX_SEARCHES


def test_search_issues_retries_once_with_any_keyword_and_says_so(monkeypatch):
    urls = []

    def fake_urlopen(request, timeout):
        urls.append(urllib.parse.unquote(request.full_url))
        if " OR " not in urls[-1]:
            return FakeResponse(b'{"items": []}')
        payload = {"items": [{"number": 719, "title": "T", "state": "open", "html_url": "u"}]}
        return FakeResponse(json.dumps(payload).encode())

    monkeypatch.setattr(rc.urllib.request, "urlopen", fake_urlopen)
    out = call(rc.search_issues, query="task conditions OR gemini")
    assert len(urls) == 2
    assert urls[1].endswith("is:issue task OR conditions OR gemini")
    assert out.splitlines()[0].startswith("no issue contains all the keywords")
    assert out.splitlines()[1] == "#719 [open] T"
    assert rc._state["calls"] == [{"query": "task conditions gemini", "all_keywords": 0, "any_keyword": True, "hits": 1}]


def test_search_issues_tops_up_a_short_result_with_any_keyword_matches(monkeypatch):
    def issue(number):
        return {"number": number, "title": f"T{number}", "state": "open", "html_url": "u"}

    def fake_urlopen(request, timeout):
        loose = " OR " in urllib.parse.unquote(request.full_url)
        numbers = [834, 882, 759, 717, 888] if loose else [834, 488]
        return FakeResponse(json.dumps({"items": [issue(n) for n in numbers]}).encode())

    monkeypatch.setattr(rc.urllib.request, "urlopen", fake_urlopen)
    out = call(rc.search_issues, query="doctor check-turn retry").splitlines()
    assert out[:2] == ["#834 [open] T834", "#488 [open] T488"]
    assert out[2].startswith("other issues that contain any of the keywords")
    assert out[3:] == ["#882 [open] T882", "#759 [open] T759", "#717 [open] T717", "#888 [open] T888"]
    assert {717, 759} <= set(rc._state["seen"])
    assert rc._state["calls"] == [{"query": "doctor check-turn retry", "all_keywords": 2, "any_keyword": True, "hits": 6}]


def test_search_issues_does_not_top_up_a_full_result(monkeypatch):
    urls = []

    def fake_urlopen(request, timeout):
        urls.append(request.full_url)
        items = [{"number": n, "title": "T", "state": "open", "html_url": "u"} for n in range(1, rc.PER_SEARCH + 1)]
        return FakeResponse(json.dumps({"items": items}).encode())

    monkeypatch.setattr(rc.urllib.request, "urlopen", fake_urlopen)
    out = call(rc.search_issues, query="a b")
    assert len(urls) == 1
    assert len(out.splitlines()) == rc.PER_SEARCH


def test_search_issues_does_not_retry_a_single_keyword(monkeypatch):
    urls = []

    def fake_urlopen(request, timeout):
        urls.append(request.full_url)
        return FakeResponse(b'{"items": []}')

    monkeypatch.setattr(rc.urllib.request, "urlopen", fake_urlopen)
    assert call(rc.search_issues, query="doctor") == "no matching issues"
    assert len(urls) == 1


def test_search_issues_reports_http_errors_without_raising(monkeypatch):
    def fake_urlopen(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 403, "rate limited", {}, None)

    monkeypatch.setattr(rc.urllib.request, "urlopen", fake_urlopen)
    assert call(rc.search_issues, query="a b") == "search failed with HTTP 403"
    assert rc._state["calls"] == [{"query": "a b", "error": 403}]


class FakeResult:
    def __init__(self, text):
        self.text = text


class FakeAgent:
    def __init__(self, replies, log, sid):
        self.replies, self.log, self.sid = replies, log, sid

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def run(self, message, timeout_seconds=None):
        self.log.append(self.sid)
        return FakeResult(self.replies.pop(0))


CANNED = "openminion: I could not safely update the task conditions. Please restate."


def test_run_turn_retries_in_a_fresh_session_when_the_runtime_sends_its_canned_reply():
    replies, log, ran = [CANNED, "done"], [], {"tool": False}

    def make(sid):
        return FakeAgent(replies, log, sid)

    result, attempts = rc.run_turn(make, "m", session_id="s", timeout=5, done=lambda: ran["tool"])
    assert (result.text, attempts) == ("done", 2)
    assert log == ["s-1", "s-2"]


def test_run_turn_gives_up_after_max_attempts():
    replies, log = [CANNED] * rc.MAX_ATTEMPTS, []
    result, attempts = rc.run_turn(lambda sid: FakeAgent(replies, log, sid), "m", session_id="s", timeout=5, done=lambda: False)
    assert attempts == rc.MAX_ATTEMPTS
    assert len(log) == rc.MAX_ATTEMPTS
    assert rc.CANNED_CLARIFY in result.text


def test_run_turn_does_not_retry_when_the_tool_ran():
    replies, log = [CANNED], []
    _, attempts = rc.run_turn(lambda sid: FakeAgent(replies, log, sid), "m", session_id="s", timeout=5, done=lambda: True)
    assert attempts == 1


# ---- rules added after a review of the submission ----


@pytest.mark.parametrize("name", rc.CORE_CHECKS)
def test_ready_does_not_survive_any_failed_core_check(name):
    assert rc.settle(verdict(), SEEN, checks(**{name: False}))[0] == "needs_work"


def test_ready_with_something_the_model_listed_as_missing_becomes_needs_work():
    assert rc.settle(verdict(missing=["the exact command line"]), {}, ALL_OK)[0] == "needs_work"
    assert rc.settle(verdict(missing=["version and platform"]), {}, ALL_OK)[0] == "ready"


def test_text_already_accepted_for_one_item_does_not_count_again_in_part():
    reused = verdict(expected_passage="Run openminion ... doctor --check-turn.")
    result, unverified = rc.verify_quotes(reused, DRAFT)
    assert result["steps"] is True
    assert result["expected"] is False
    assert unverified == ["expected"]


def http_403(request, timeout):
    raise urllib.error.HTTPError(request.full_url, 403, "rate limit", None, None)


def test_a_failed_search_does_not_count_towards_the_search_rule(monkeypatch):
    monkeypatch.setattr(rc.urllib.request, "urlopen", http_403)
    for _ in range(2):
        assert call(rc.search_issues, query="doctor retry") == "search failed with HTTP 403"
    assert submit().startswith("rejected: the issue search has found nothing yet (0 completed search)")
    assert rc._state["verdict"] is None


def test_a_failed_any_keyword_search_keeps_the_all_keyword_results(monkeypatch):
    def fake_urlopen(request, timeout):
        if " OR " in urllib.parse.unquote(request.full_url):
            return http_403(request, timeout)
        payload = {"items": [{"number": 719, "title": "T", "state": "open", "html_url": "u"}]}
        return FakeResponse(json.dumps(payload).encode())

    monkeypatch.setattr(rc.urllib.request, "urlopen", fake_urlopen)
    assert call(rc.search_issues, query="task conditions") == "#719 [open] T"
    assert 719 in rc._state["seen"]
    assert rc._state["calls"] == [{"query": "task conditions", "any_keyword_error": 403, "hits": 1}]


def fake_turns(monkeypatch, *, calls, seen, model_verdict):
    """Replace the model turns: the state is what the tools would have left."""

    def run_turn(make_agent, message, *, session_id, timeout, done):
        rc._state.update(calls=list(calls), seen=dict(seen), verdict=model_verdict)
        return FakeResult("done"), 1

    monkeypatch.setattr(rc, "run_turn", run_turn)


def test_no_verdict_when_every_search_failed(monkeypatch, capsys):
    failed = [{"query": "a b", "error": 403}] * rc.MAX_SEARCHES
    fake_turns(monkeypatch, calls=failed, seen={}, model_verdict=verdict())
    with pytest.raises(rc.SearchUnavailable):
        rc.check(DRAFT, repo="openminion/openminion", agent_id=None, timeout=5)
    draft = pathlib.Path(__file__).resolve().parents[1] / "samples" / "report1.md"
    monkeypatch.setattr(sys, "argv", ["repro_check.py", str(draft)])
    assert rc.main() == 6
    assert capsys.readouterr().out.startswith("no verdict: the issue search failed (403, 403, 403, 403)")


def test_the_next_step_follows_the_final_verdict_when_the_application_changed_it(monkeypatch):
    model = verdict(
        possible_duplicates=[rc.Duplicate(number=719, why="same failure")],
        next_step="File the report noting that it complements #719.",
    )
    fake_turns(monkeypatch, calls=[{"query": "a b", "hits": 1}], seen=SEEN, model_verdict=model)
    result = rc.check(DRAFT, repo="openminion/openminion", agent_id=None, timeout=5)
    assert (result["model_verdict"], result["verdict"]) == ("ready", "likely_duplicate")
    assert result["next_step"].startswith("Read #719 before filing.")
    assert result["model_next_step"] == "File the report noting that it complements #719."
    shown = rc.render(result)
    assert "next step: Read #719 before filing." in shown
    assert 'written for its own verdict "ready"' in shown


def test_the_models_next_step_is_kept_when_the_verdict_was_not_changed(monkeypatch):
    fake_turns(monkeypatch, calls=[{"query": "a b", "hits": 1}], seen=SEEN, model_verdict=verdict())
    result = rc.check(DRAFT, repo="openminion/openminion", agent_id=None, timeout=5)
    assert (result["verdict"], result["next_step"]) == ("ready", "File it.")
    assert "written for its own verdict" not in rc.render(result)
