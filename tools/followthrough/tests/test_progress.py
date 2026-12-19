"""Progress lines of a model sweep: counts only, on standard error, one per finished reader turn."""

import io
import json
from pathlib import Path

import pytest

from followthrough import agents, cli, config, sweep
from followthrough.progress import Progress
from followthrough.spend import TurnCost
from followthrough.state import ThreadState, verify
from test_digest import SNAPSHOT, STATES, _FakeGitHub

ROOT = Path(__file__).resolve().parents[1]
THREADS = {t["number"]: t for t in SNAPSHOT["threads"]}
GOOD = {s["number"]: s for s in STATES["states"]}


def _cost(usd):
    return TurnCost(model="m", input_tokens=1, output_tokens=1, usd=usd, estimated=False)


def _valid(number=101):
    return agents.ReadOutcome(number, checked=verify(ThreadState.model_validate(GOOD[number]), THREADS[number]),
                              cost=_cost(0.01))


def _rejected(number=101):
    state = ThreadState.model_validate(dict(GOOD[number], open_request_quote="words nobody wrote"))
    return agents.ReadOutcome(number, checked=verify(state, THREADS[number]), cost=_cost(0.01))


def test_turn_line_counts_every_kind_of_turn_once():
    out, ticks = io.StringIO(), iter([0.0, 5.0, 65.0, 125.0])
    progress = Progress(1, "en", out, clock=lambda: next(ticks))
    progress.plan(to_read=4, cached=2, decided=7, model="m")
    for outcome in (_valid(), _rejected(), agents.ReadOutcome(102, error="provider_error", cost=_cost(0.02)),
                    agents.ReadOutcome(103, error="budget_stopped")):
        progress.turn(outcome)
    lines = out.getvalue().splitlines()
    assert len(lines) == 4  # the plan and three turns; the thread that never started is not a turn
    assert lines[-1].startswith("[3/4] valid 1")
    assert "rejected by the quote check 1" in lines[-1] and "failed 1" in lines[-1]
    assert "USD 0.040" in lines[-1] and lines[-1].endswith("2:05")


@pytest.mark.parametrize("every,lines", [(0, 0), (1, 5), (2, 2)])
def test_progress_every_sets_how_often_a_line_is_printed(every, lines):
    out = io.StringIO()
    progress = Progress(every, "en", out)
    for _ in range(5):
        progress.turn(_valid())
    assert len(out.getvalue().splitlines()) == lines


def test_drafts_line_counts_what_the_ledger_held_back():
    out = io.StringIO()
    Progress(1, "en", out).drafts({"ledger": {"changed": 1, "new": 1, "unchanged": 4}, "saved": 1, "not_saved": 1})
    assert out.getvalue() == config.t("progress.drafts", "en", saved=1, not_saved=1, held=4) + "\n"


def test_negative_progress_every_is_refused():
    with pytest.raises(ValueError, match="progress_every"):
        Progress(-1)


@pytest.mark.parametrize("lang", ["en", "ms"])
def test_live_sweep_reports_progress_on_stderr_without_thread_text(lang, monkeypatch, tmp_path, capsys):
    import followthrough.github as gh

    def fake_read_threads(snapshot, numbers, *, on_read=None, **kwargs):
        report = agents.ReadReport(outcomes=[_valid(n) for n in numbers], session_id="s")
        for outcome in report.outcomes:
            on_read(outcome)
        return report

    class NoCache:
        def __init__(self, *args):
            pass

        def split(self, threads):
            return [t["number"] for t in threads], []

        def update(self, *args):
            pass

        save = update

    monkeypatch.setattr(gh, "GitHub", _FakeGitHub)
    monkeypatch.setattr(sweep, "ReadingCache", NoCache)
    monkeypatch.setattr(agents, "write_agents_json", lambda *a: tmp_path / "agents.json")
    monkeypatch.setattr(agents, "read_threads", fake_read_threads)
    monkeypatch.setenv(config.load("models")["key_env"], "test-key-not-real")
    monkeypatch.setenv(config.load("policy")["github"]["token_env"], "test-token-not-real")
    argv = ["--lang", lang, "sweep", "--live", "--repo", "o/r", "--now", SNAPSHOT["fixture"]["now"],
            "--format", "json", "--out", str(tmp_path)]
    assert cli.main(argv) == cli.EXIT_OK
    captured = capsys.readouterr()
    json.loads(captured.out)  # standard output is still only the digest
    read = len([line for line in captured.err.splitlines() if line.startswith("[")])
    assert read and f"[{read}/{read}]" in captured.err
    assert config.t("progress.fetching", lang, repo="o/r") in captured.err
    for thread in SNAPSHOT["threads"]:
        assert thread["title"] not in captured.err
        assert f"#{thread['number']}" not in captured.err
