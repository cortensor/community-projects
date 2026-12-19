"""The bug reader and the reviewer subagent, offline: every quote is looked up, and the reviewer can veto but never rescue."""
from types import SimpleNamespace

import pytest

from fixwatch import extract, project, review, runner

ISSUE = {"number": 7, "title": "parse drops the unit", "body": 'parse("5 km") returns a value\nwithout its   unit.', "createdAt": "2026-02-15T00:00:00Z"}
GOOD = "import demo_pkg\nassert_unit = demo_pkg.parse('5 km').unit"
OTHER = "import demo_pkg\nrounding = demo_pkg.round(2.5)"
YES = {"tests_reported_bug": True, "issue_quote": 'parse("5 km") returns a value without its unit.', "script_line": "import demo_pkg"}
NO = YES | {"tests_reported_bug": False, "problem": "it tests rounding, not the unit"}
SPEC = {"trigger": "parse a length", "trigger_quote": 'parse("5 km")', "actual": "no unit", "actual_quote": "returns a value without its unit"}


@pytest.fixture
def world(monkeypatch, tmp_path):
    """A writer that submits one script per turn, a gate whose runs are scripted, and a reviewer with canned answers."""
    w = SimpleNamespace(scripts=[GOOD], answers=[YES], sent=[], asked=[], children=[], fixed_on_new=True, in_tool=False, specs=[SPEC], spec_asked=[])
    demo = project.Project("demo-pkg", "demo_pkg", {v: {"uploaded": f"2026-0{i}-01T10:00:00", "hashes": []} for i, v in enumerate(("1.2", "1.10"), 2)})

    class Writer:
        agent_id = "profile-x"
        def __init__(self, tools, **k): self.read, self.check = tools
        def __enter__(self): return self
        def __exit__(self, *a): ...
        def run_stream(self, text, **k):
            w.sent.append(text)
            w.in_tool = True
            w.read = getattr(self.read, "func", self.read)()
            getattr(self.check, "func", self.check)(code=w.scripts[min(len(w.sent), len(w.scripts)) - 1], version="1.2")
            w.in_tool = False
            return SimpleNamespace(text="DONE, it surely tests the issue", stats=None)

    class Child:
        agent_id = None
        def run(self, text, session_id, **k):
            assert not w.in_tool
            w.asked.append((session_id, text))
            a = w.answers[min(len(w.asked), len(w.answers)) - 1]
            if isinstance(a, Exception):
                raise a
            return SimpleNamespace(output=review.Review(**a), stats={"input_tokens": 10, "llm_calls": 1})

    class Reader(Child):
        def __init__(self, tools, output_type, agent_id, **k):
            assert tools == [] and output_type is review.BugSpec
            self.agent_id = agent_id
        def __enter__(self): return self
        def __exit__(self, *a): ...
        def run(self, text, **k):
            assert not w.sent  # before the writer starts
            w.spec_asked.append(text)
            a = w.specs[min(len(w.spec_asked), len(w.specs)) - 1]
            if isinstance(a, Exception):
                raise a
            return SimpleNamespace(output=review.BugSpec(**a), stats={"input_tokens": 5})

    def subagent(parent, **k):
        w.children.append((Child(), k))
        return w.children[-1][0]

    def once(script, version, timeout=0, shown=None, project=None):
        bug = version == "1.2" or not w.fixed_on_new
        return runner.Run(version, 1 if bug else 0, 0.1, "BUG: no unit" if bug else "FIXED: unit", "", "0")
    monkeypatch.setattr(extract, "Agent", Writer)
    monkeypatch.setattr(review, "subagent", subagent)
    monkeypatch.setattr(review, "Agent", Reader)
    monkeypatch.setattr(review, "configured_model", lambda agent_id: "fake/1")
    monkeypatch.setattr(review.time, "sleep", lambda s: None)
    monkeypatch.setattr(runner, "run_once", once)
    monkeypatch.setattr(extract, "TRACES", tmp_path)
    monkeypatch.setattr(extract, "APPROVED", tmp_path / "approved.json")
    w.run = lambda: extract.extract(ISSUE, auto_approve=True, project=demo)
    return w


def test_an_approved_script_is_accepted_and_the_answer_is_recorded(world):
    res = world.run()
    assert (res.status, res.code) == ("READY", GOOD)
    (child, args), rec = world.children[0], res.agents[1]
    assert child.agent_id == "profile-x" and args["tools"] == [] and args["timeout_seconds"]  # openminion#949, #973
    assert (rec["verdict"], rec["model"], rec["usage"]["input_tokens"], rec["failures"]) == ("APPROVED", "fake/1", 10, [])
    assert rec["issue_quote"] == YES["issue_quote"] and rec["script"] == GOOD
    assert "surely" not in world.asked[0][1] and "BUG: no unit" in world.asked[0][1]  # the writer's own claim is not passed on


def test_a_veto_goes_back_to_the_writer_with_the_same_round_limit(world):
    world.scripts, world.answers = [OTHER, GOOD], [NO | {"script_line": "rounding = demo_pkg.round(2.5)"}, YES]
    res = world.run()
    assert res.status == "READY" and res.code == GOOD and "it tests rounding, not the unit" in world.sent[1]
    assert [a["verdict"] for a in res.agents[1:]] == ["VETOED", "APPROVED"]


def test_a_script_that_is_always_vetoed_is_refused(world):
    world.scripts, world.answers = [GOOD, GOOD + "\n#2", GOOD + "\n#3", GOOD + "\n#4"], [NO]
    res = world.run()
    assert (res.status, res.code, len(world.sent)) == ("VETOED", None, 1 + extract.FEEDBACK_ROUNDS)
    assert "rounding" in res.reason


def test_an_invented_quote_is_asked_again_then_unreviewed(world):
    world.answers = [YES | {"issue_quote": "the parser crashes on every input"}]
    res = world.run()
    assert (res.status, res.code, len(world.asked), len(world.sent)) == ("UNREVIEWED", None, 2, 1)
    assert "issue_quote is not in the issue" in world.asked[1][1] and world.asked[0][0] != world.asked[1][0]
    assert len(res.agents[1]["failures"]) == 2 and res.agents[1]["failures"][0]["reply"]["issue_quote"].startswith("the parser")


def test_a_provider_error_is_unreviewed_not_accepted(world):
    world.answers = [extract.ProviderError("router_error", code="PROVIDER_ERROR")]
    res = world.run()
    assert (res.status, res.code) == ("UNREVIEWED", None)
    assert res.agents[1]["failures"][1]["why"] == ["provider error: PROVIDER_ERROR"]


def test_an_approval_never_rescues_a_script_the_gate_refuses(world):
    world.fixed_on_new = False
    res = world.run()
    assert res.agents[1]["verdict"] == "APPROVED"
    assert (res.status, res.code) == ("CANNOT_REPRODUCE", None) and "never seen to pass" in res.reason


def test_quotes_ignore_whitespace_but_not_content():
    assert review.quoted("returns a value without\n its unit", ISSUE["body"]) and not review.quoted("returns no value", ISSUE["body"])
    assert not review.quoted("a", ISSUE["body"]) and not review.quoted("", ISSUE["body"])
    md = "**`Constant` fields can no longer be used with `required=True`**"
    assert review.in_issue("Constant fields can no longer be used with required=True.", md) and not review.in_issue("Constant fields can be used with required=True", md)
    assert review.check_review(review.Review(**(NO | {"problem": " "})), f"{ISSUE['title']}\n{ISSUE['body']}", GOOD) == ["problem is empty"]


def test_an_approval_that_names_a_problem_is_no_approval(world):
    world.answers = [NO | {"tests_reported_bug": True}]
    res = world.run()
    assert (res.status, res.code) == ("UNREVIEWED", None) and "problem is not empty" in res.agents[1]["failures"][0]["why"][0]


def test_the_model_comes_from_the_profile_that_runs(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENMINION_HOME", str(tmp_path))
    assert review.configured_model(None) is None
    (tmp_path / ".openminion").mkdir()
    (tmp_path / ".openminion" / "agents.json").write_text(
        '{"default_agent": "a", "providers": {"ollama": {"model": "m1"}}, "agents": {"a": {"provider": "ollama"},'
        ' "b": {"provider": "openai", "model_connections": {"c": {"models": ["m2"]}}}}}')
    assert (review.configured_model(None), review.configured_model("b")) == ("ollama/m1", "openai/m2")


def test_the_checked_spec_reaches_the_writer_and_the_reviewer(world):
    res = world.run()
    assert (res.agents[0]["agent"], res.agents[0]["verdict"], res.agents[0]["spec"]) == ("bug_reader", "CHECKED", SPEC)
    assert world.read["bug_spec"] == SPEC and "expected" not in world.read["bug_spec"]  # not in the issue: stays empty
    assert "<bug_spec>" in world.asked[0][1] and "parse a length" in world.asked[0][1]


def test_an_invented_spec_quote_is_asked_again(world):
    world.specs = [SPEC | {"expected": "a Quantity", "expected_quote": "I expect a Quantity"}, SPEC]
    res = world.run()
    assert len(world.spec_asked) == 2 and "expected_quote is not in the issue" in world.spec_asked[1]
    assert res.agents[0]["verdict"] == "CHECKED" and len(res.agents[0]["failures"]) == 1


@pytest.mark.parametrize("bad", [SPEC | {"expected": "a guess without a quote"}, extract.ProviderError("x", code="PROVIDER_ERROR")])
def test_after_two_bad_specs_the_issue_text_alone_is_used(world, bad):
    world.specs = [bad]
    res = world.run()
    assert (res.status, res.agents[0]["verdict"], res.agents[0]["spec"], len(res.agents[0]["failures"])) == ("READY", "NO_SPEC", {}, 2)
    assert "bug_spec" not in world.read and "<bug_spec>" not in world.asked[0][1]
