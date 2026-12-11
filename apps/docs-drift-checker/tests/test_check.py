"""check() control flow with a fake Agent (no model needed)."""
from types import SimpleNamespace

import pytest
from openminion import AgentOutputValidationError, ProviderError

import main
from drift import tools
from drift.agent import DriftReport

REPORT = DriftReport(repo="r", claims_checked=1, summary="s", findings=[])


class FakeAgent:
    """Turn 1 runs `work`, turn 2 returns the JSON report."""

    def __init__(self, work):
        self.work, self.turn = work, 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def run(self, message, **kw):
        self.turn += 1
        if self.turn == 1:
            return self.work()
        return SimpleNamespace(output=REPORT, text="", stats={"steps": 1})


def use(monkeypatch, *agents):
    queue = list(agents)
    monkeypatch.setattr(main, "build_agent", lambda repo, tag="": queue.pop(0))
    monkeypatch.setattr(main.time, "sleep", lambda s: None)


def test_canned_reply_without_tools_raises_no_work_done(monkeypatch, tmp_path):
    use(monkeypatch, FakeAgent(lambda: SimpleNamespace(output=None, text="I could not safely update", stats={})))
    with pytest.raises(main.NoWorkDone):
        main.check(str(tmp_path), approve=lambda *a: True)


def test_tool_work_in_prose_still_gives_report(monkeypatch, tmp_path):
    def work():  # model used a tool, skipped write_report, ended in prose
        tools.list_doc_files(str(tmp_path))
        raise AgentOutputValidationError("not json", raw_text="found 1 issue")
    use(monkeypatch, FakeAgent(work))
    assert main.check(str(tmp_path), approve=lambda *a: True) == REPORT


def test_503_is_retried_then_succeeds(monkeypatch, tmp_path):
    def busy():
        raise ProviderError("PROVIDER_ERROR: openai request failed with HTTP 503")
    def work():
        tools.list_doc_files(str(tmp_path))
        return SimpleNamespace(output=None, text="done", stats={})
    use(monkeypatch, FakeAgent(busy), FakeAgent(work))
    assert main.check(str(tmp_path), approve=lambda *a: True) == REPORT
    assert main.LAST_STATS == {"work": {}, "json": {"steps": 1}}


def test_non_transient_error_is_not_retried(monkeypatch, tmp_path):
    def auth():
        raise ProviderError("PROVIDER_ERROR: HTTP 401 invalid key")
    use(monkeypatch, FakeAgent(auth))
    with pytest.raises(ProviderError):
        main.check(str(tmp_path), approve=lambda *a: True)


def test_zero_claims_checked_is_a_failure_not_a_clean_pass(monkeypatch, tmp_path):
    empty = DriftReport(repo="r", claims_checked=0, summary="token budget", findings=[])

    class GaveUp(FakeAgent):
        def run(self, message, **kw):
            self.turn += 1
            if self.turn == 1:
                tools.list_doc_files(str(tmp_path))
                return SimpleNamespace(output=None, text="budget exhausted", stats={})
            return SimpleNamespace(output=empty, text="", stats={})

    use(monkeypatch, GaveUp(None))
    with pytest.raises(main.NoWorkDone):
        main.check(str(tmp_path), approve=lambda *a: True)
