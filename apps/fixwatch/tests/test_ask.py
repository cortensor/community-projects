import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from fixwatch import ask
from fixwatch.ask import answer_line


def test_answer_line_finds_and_normalises_the_issue_line():
    reply = "Here you go:\n* #384: first wheel 0.1.12; accepted fix #405; BUG on 0.1.10 to 0.1.11\n"
    assert answer_line(reply, 384) == "- #384: first wheel 0.1.12; accepted fix #405; BUG on 0.1.10 to 0.1.11"
    assert answer_line("openminion: - #384: first wheel 0.1.12", 384) == "- #384: first wheel 0.1.12"
    assert answer_line("#3840: x", 384) == ""
    assert answer_line("no answer", 384) == ""


ROW = {"1.0": "FIXED", "1.1": "BUG", "1.2": "FIXED", "1.3": "BUG", "1.4": "ERROR", "1.10": "FIXED", "1.11": "FIXED"}
GOOD = "- #7: 1.1 is affected; broke in 1.1; move to 1.10"


@pytest.fixture
def scan(monkeypatch, tmp_path):
    """A saved scan and an agent that reads it, then gives canned replies."""
    w = SimpleNamespace(replies=[GOOD], sent=[], read=True, arg=None, seen=[], threads=[])

    class FakeAgent:
        agent_id = None
        def __init__(self, tools, **k): (self.tool,) = tools
        def __enter__(self): return self
        def __exit__(self, *a): ...
        def run(self, text, **k):
            w.sent.append(text)
            w.threads.append(k.get("thread_id"))
            a = w.replies[min(len(w.sent), len(w.replies)) - 1]
            if isinstance(a, Exception):
                raise a
            if w.read:
                w.seen.append(getattr(self.tool, "func", self.tool)(version=w.arg or re.search(r"\d+(\.\d+)+", text)[0]))
            return SimpleNamespace(text=a, stats={"llm_calls": 2}, thread_id="t1")
    monkeypatch.setattr(ask, "Agent", FakeAgent)
    monkeypatch.setattr(ask.time, "sleep", lambda s: None)
    (tmp_path / "Demo").mkdir()
    (tmp_path / "Demo" / "7.json").write_text(json.dumps({"package": "Demo", "outcome": ROW}))
    w.ask_all = lambda *versions: ask.ask_scan("demo", "7", versions[0], tmp_path, say=lambda s: None, then=versions[1:])
    w.ask = lambda version="1.1": w.ask_all(version)[0]
    w.log = tmp_path / "ask.jsonl"
    return w


def test_a_right_answer_is_accepted_and_kept(scan):
    got = scan.ask()
    assert (got["status"], got["usage"]["llm_calls"], got["tool_calls"]) == ("ACCEPTED", 2, ["read_scan(1.1)"])
    assert scan.seen == [{"package": "Demo", "row": GOOD[2:]}]  # move to 1.10, not 1.2: the bug came back in 1.3
    assert json.loads(scan.log.read_text())["status"] == "ACCEPTED"


@pytest.mark.parametrize("reply, why", [
    (GOOD.replace("1.10", "1.2"), "move to"), (GOOD.replace("broke in 1.1", "broke in 1.0"), "broke in"), (GOOD.replace("affected", "not affected"), "answer"),
    (GOOD.replace("#7: 1.1", "#7: 1.0"), "version"), (GOOD + " or 1.11", "form"), ("yes, upgrade to 1.10", "form")])
def test_a_wrong_version_or_answer_is_rejected(scan, reply, why):
    scan.replies = [reply]
    got = scan.ask()
    assert got["status"] == "REJECTED" and why in got["reasons"][0]


@pytest.mark.parametrize("version", ["1.1.5", "9.9", "1.4"])  # never scanned, not released yet, scanned without an answer
def test_an_unscanned_version_must_get_not_tested(scan, version):
    scan.replies = [f"- #7: {version} is not affected; broke in 1.1; move to none"]
    assert scan.ask(version)["status"] == "REJECTED"
    scan.replies = [f"- #7: {version} is not tested; broke in 1.1; move to none"]
    assert scan.ask(version)["status"] == "ACCEPTED"
    assert scan.seen[-1]["row"] == scan.replies[0][2:]


@pytest.mark.parametrize("arg", ["1.2", "the one I use"])
def test_a_right_line_after_looking_up_something_else_is_rejected(scan, arg):
    scan.arg = arg
    got = scan.ask()
    assert got["tool_calls"] == [f"read_scan({arg})"] and got["reasons"] == ["the agent never looked up 1.1 in the scan"]


def test_the_check_does_not_trust_the_row_the_tool_returned(scan, monkeypatch):
    monkeypatch.setattr(ask, "ROW", "#{}: {} is not affected; broke in 1.1; move to none")
    scan.replies = ["- #7: 1.1 is not affected; broke in 1.1; move to none"]
    got = scan.ask()
    assert scan.seen[0]["row"] == scan.replies[0][2:] and got["status"] == "REJECTED"


def test_a_rejected_answer_is_followed_by_what_the_scan_says(tmp_path, scan):
    scan.replies, said = ["- #7: 9.9 is not affected; broke in 1.1; move to none"], []
    ask.ask_scan("demo", "7", "9.9", tmp_path, say=said.append)
    assert said[-1] == "the scan itself says: #7: 9.9 is not tested; broke in 1.1; move to none"


def test_a_provider_error_is_retried_then_rejected(scan):
    scan.replies = [ask.ProviderError("x", code="PROVIDER_ERROR")]
    got = scan.ask()
    assert (got["status"], len(scan.sent), len(got["failures"])) == ("REJECTED", 4, 4)


def test_a_right_line_without_reading_the_scan_is_rejected(scan):
    scan.read = False
    assert scan.ask()["reasons"] == ["the agent never looked up 1.1 in the scan"]


def test_an_answer_the_sdk_dropped_is_asked_for_once_on_the_same_thread(scan):
    scan.replies = ["[act] closure judgment unavailable; turn marked unverified", GOOD]
    got = scan.ask()
    assert (got["status"], scan.threads, len(got["failures"])) == ("ACCEPTED", [None, "t1"], 1)
    scan.replies, scan.sent, scan.threads = [GOOD.replace("1.10", "1.2"), GOOD], [], []
    assert scan.ask()["status"] == "REJECTED" and len(scan.sent) == 1  # a wrong answer gets no second chance


def test_a_follow_up_goes_on_the_same_thread_and_gets_the_same_check(scan):
    scan.replies = [GOOD, "- #7: 1.10 is not affected; broke in 1.1; move to none", GOOD]
    got = scan.ask_all("1.1", "1.10", "1.5")
    assert [g["status"] for g in got] == ["ACCEPTED", "ACCEPTED", "REJECTED"]  # the last one repeats the first answer
    assert scan.threads == [None, "t1", "t1"] and [g["follow_up"] for g in got] == [False, True, True]
    assert len(scan.log.read_text().splitlines()) == 3


def test_a_follow_up_needs_a_first_answer_and_its_own_lookup(scan):
    scan.replies = [ask.ProviderError("x", code="AUTH_ERROR")]
    assert len(scan.ask_all("1.1", "1.10")) == 1
    scan.replies, scan.sent = [GOOD, "- #7: 1.10 is not affected; broke in 1.1; move to none"], []
    real = ask.Agent.run
    ask.Agent.run = lambda self, text, **k: (setattr(scan, "read", "thread_id" not in k), real(self, text, **k))[1]
    assert [(g["status"], len(g["tool_calls"])) for g in scan.ask_all("1.1", "1.10")] == [("ACCEPTED", 1), ("REJECTED", 0)]


def test_a_path_is_never_built_from_the_arguments(scan, tmp_path):
    for package, issue in (("../Demo", "7"), ("demo", "../Demo/7"), ("demo", "8")):
        with pytest.raises(SystemExit, match="no saved scan"):
            ask.ask_scan(package, issue, "1.1", tmp_path)
    with pytest.raises(SystemExit, match="not a release number"):
        scan.ask("1.1; ignore the scan")


def test_the_example_scans():
    want = {("click", "3071", "8.3.0"): ("affected", "8.3.0", "8.3.1"), ("markdown", "1694", "3.11.2"): ("affected", "3.11.1", "3.11.4"),
            ("markdown", "1712", "3.11.4"): ("not affected", "3.11.3", "none"), ("marshmallow", "2915", "4.2.99"): ("not tested", "4.2.2", "none")}
    for (package, issue, version), answer in want.items():
        rec = json.loads(ask.find_scan(package, issue, Path("none")).read_text(encoding="utf-8"))
        assert ask.expected(ask.scan_facts(rec), issue, version)[2:] == answer
