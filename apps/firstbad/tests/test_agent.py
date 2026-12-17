import json
from pathlib import Path

from conftest import LocalEnvs
from support.fakemodel import FakeModel, call, text, tool_names

import firstbad
from firstbad.agent import (
    MAX_INSPECTS,
    MAX_REJECTED,
    MAX_WRITES,
    TestWriter,
    explain_change,
    write_test_with_agent,
)
from firstbad.pypi import Release
from firstbad.runner import TestRunner

RELEASES = [Release("1.1", "", None, False), Release("1.2", "", None, False)]


def local_runner(*args, **kwargs):
    return TestRunner(*args, envs=LocalEnvs(), use_cache=False, **kwargs)


def writer(tmp_path):
    return TestWriter("pkg", RELEASES, tmp_path / "w", runner_factory=local_runner)


def scripted(steps):
    """Play `steps` (a list of messages) on requests that offer FirstBad's tools."""
    state = {"i": 0}

    def script(body):
        if "write_test" not in tool_names(body):
            return text(json.dumps({"ok": True}))
        i = state["i"]
        state["i"] += 1
        return steps[i] if i < len(steps) else text("done")

    return script


BUG = "total = 1\nassert total == 2, 'total is wrong'\n"
FINE = "print('fine')\n"


def test_agent_reproduces_and_ledger_confirms(tmp_path, openminion_config):
    steps = [
        call("write_test", {"code": BUG, "symptom": "total is wrong"}, "c1"),
        call("run_test", {"version": "1.2"}, "c2"),
        text("Reproduced on 1.2."),
    ]
    approvals = []
    with FakeModel(scripted(steps)) as fm:
        cfg = openminion_config(fm.base_url)
        draft = write_test_with_agent(
            writer(tmp_path),
            "Total is wrong in 1.2",
            "1.2",
            approve=lambda name, args, aid: approvals.append(name) or True,
            config_path=cfg,
            agent_id="openminion",
        )
    assert draft.accepted
    assert draft.verdict.reason == "AssertionError: total is wrong"
    assert [e.tool for e in draft.ledger] == ["write_test", "run_test"]
    assert "run_test" in approvals  # running code goes through OpenMinion's approval


def test_model_claim_without_ledger_is_rejected(tmp_path, openminion_config):
    # The model says it reproduced the bug, but the test passed.
    steps = [
        call("write_test", {"code": FINE, "symptom": "fine"}, "c1"),
        call("run_test", {"version": "1.2"}, "c2"),
        text("Reproduced the bug on 1.2!"),
    ]
    with FakeModel(scripted(steps)) as fm:
        draft = write_test_with_agent(
            writer(tmp_path),
            "Total is wrong",
            "1.2",
            approve=lambda *a: True,
            config_path=openminion_config(fm.base_url),
            agent_id="openminion",
        )
    assert not draft.accepted
    assert "no run of the final test" in draft.reason


def test_denied_run_never_executes(tmp_path, openminion_config):
    steps = [
        call("write_test", {"code": BUG, "symptom": "total is wrong"}, "c1"),
        call("run_test", {"version": "1.2"}, "c2"),
        text("Couldn't run it."),
    ]
    w = writer(tmp_path)
    with FakeModel(scripted(steps)) as fm:
        draft = write_test_with_agent(
            w,
            "Total is wrong",
            "1.2",
            approve=lambda name, *a: name != "run_test",
            config_path=openminion_config(fm.base_url),
            agent_id="openminion",
        )
    assert not draft.accepted
    assert w.runs == 0


def test_writer_rejects_bad_input(tmp_path):
    w = writer(tmp_path)
    assert json.loads(w.run_test("1.2"))["error"] == "call write_test first"
    assert "SyntaxError" in json.loads(w.write_test("def (:", "x"))["error"]
    assert json.loads(w.write_test(BUG, "   "))["error"] == "symptom is empty"
    assert "word for word" in json.loads(w.write_test(BUG, "sum is off"))["error"]
    assert w.code == ""  # a rejected test is not kept
    assert json.loads(w.write_test(BUG, "total is wrong"))["ok"]
    assert "unknown release" in json.loads(w.run_test("9.9"))["error"]


def test_changed_test_needs_a_new_run(tmp_path):
    w = writer(tmp_path)
    w.write_test(BUG, "total is wrong")
    w.run_test("1.2")
    assert w.confirmed("1.2") is not None
    w.write_test(BUG + "# edited\n", "total is wrong")
    assert w.confirmed("1.2") is None


NOTES = "## 1.2\n- Fix the total when the list is empty.\n- Faster import."


def test_explain_keeps_only_exact_quotes(openminion_config):
    def script(body):
        return text(
            json.dumps(
                {
                    "quote": "Fix the total when the list is empty.",
                    "why": "The fix matches the symptom.",
                }
            )
        )

    with FakeModel(script) as fm:
        reason, info = explain_change(
            "pkg",
            "1.1",
            "1.2",
            "the bug stopped",
            NOTES,
            bug="Symptom: total is wrong",
            config_path=openminion_config(fm.base_url),
            agent_id="openminion",
        )
        assert "Symptom: total is wrong" in json.dumps(fm.requests)
    assert reason and reason.quote == "Fix the total when the list is empty."

    def invented(body):
        return text(json.dumps({"quote": "Rewrote everything.", "why": "Guess."}))

    with FakeModel(invented) as fm:
        reason, info = explain_change(
            "pkg",
            "1.1",
            "1.2",
            "the bug stopped",
            NOTES,
            config_path=openminion_config(fm.base_url),
            agent_id="openminion",
        )
    assert reason.quote == "" and info.get("rejected") == "quote not found in the release notes"


def test_rejected_tests_do_not_use_up_writes(tmp_path):
    w = writer(tmp_path)
    for _ in range(MAX_REJECTED):
        assert not json.loads(w.write_test(BUG, "sum is off"))["ok"]
    assert w.writes == 0
    assert "too many rejected" in json.loads(w.write_test(BUG, "total is wrong"))["error"]
    w = writer(tmp_path)
    w.write_test(BUG, "sum is off")
    for _ in range(MAX_WRITES):
        assert json.loads(w.write_test(BUG, "total is wrong"))["ok"]
    assert json.loads(w.write_test(BUG, "total is wrong"))["error"] == "no writes left"


def test_test_that_always_fails_is_rejected(tmp_path):
    w = writer(tmp_path)
    for code in (
        "x = 1\nraise AssertionError('total is wrong: ' + str(x))\n",
        "assert False, 'total is wrong'\n",
    ):
        assert "always fails" in json.loads(w.write_test(code, "total is wrong"))["error"]
    # A top-level raise is fine when the correct behaviour exits first, as in the demo.
    demo = Path(firstbad.__file__).parent / "demos" / "openminion_251.py"
    source = demo.read_text(encoding="utf-8")
    assert json.loads(w.write_test(source, "returned as a normal answer"))["ok"]


def test_inspect_package(tmp_path):
    w = TestWriter("packaging", RELEASES, tmp_path / "w", envs=LocalEnvs())

    def look(what, query, version="1.2"):
        return json.loads(w.inspect_package(version, what, query))

    assert "packaging/version.py:" in look("search", "class Version")["output"]
    assert look("file", "packaging/version.py:1")["output"].startswith("1: ")
    assert "no such" in look("file", "../../secrets.py")["output"]
    assert "is_prerelease" in look("object", "packaging.version.Version")["output"]
    assert "use: <module>" in look("help", "packaging; echo hi")["output"]
    assert look("object", "x", version="9.9")["error"] == "unknown release"
    for _ in range(MAX_INSPECTS):
        last = look("search", "no-such-text-anywhere")
    assert last["error"] == "no inspections left"


def test_test_that_hides_errors_is_rejected(tmp_path):
    w = writer(tmp_path)
    body = "try:\n    x = 1\nexcept {}:\n    {}\nassert x == 2, 'total is wrong'\n"
    for kind in ("Exception as e", "(ValueError, BaseException)", ""):
        error = json.loads(w.write_test(body.format(kind, "x = 2"), "total is wrong"))["error"]
        assert "hides unrelated errors" in error
    assert json.loads(w.write_test(body.format("ValueError", "x = 2"), "total is wrong"))["ok"]
    checked = "if type(e).__name__ != 'MyError': raise"
    assert json.loads(w.write_test(body.format("Exception as e", checked), "total is wrong"))["ok"]
