from smokejack.assertions import StepOutput, evaluate
from smokejack.checks import Assertion, Condition
from smokejack.telemetry import compare, dig, event_counts, query_events


def out(home, **kw):
    base = dict(exit_code=0, stdout="", stderr="", home=home, started_at=99.0, ended_at=110.0)
    base.update(kw)
    return StepOutput(**base)


def test_exit_code(tmp_path):
    a = Assertion(kind="exit_code", equals=0)
    assert evaluate(a, out(tmp_path, exit_code=0)).ok
    r = evaluate(a, out(tmp_path, exit_code=3))
    assert not r.ok and "3" in r.observed
    assert not evaluate(a, out(tmp_path, exit_code=None, timed_out=True)).ok


def test_text_assertions(tmp_path):
    o = out(tmp_path, stdout="session=sdk-tool-example\n", stderr="Traceback (most recent call last)")
    assert evaluate(Assertion(kind="stdout", matches=r"session=sdk-\w+"), o).ok
    assert not evaluate(Assertion(kind="stdout", matches="nothing here"), o).ok
    assert not evaluate(Assertion(kind="output", not_matches="Traceback"), o).ok
    assert evaluate(Assertion(kind="stdout", not_matches="Traceback"), o).ok
    both = Assertion(kind="stdout", matches="session", not_matches="Traceback")
    assert evaluate(both, o).ok


def tel(event, where=(), **kw):
    return Assertion(kind="telemetry", event=event, where=[Condition(*w) for w in where], **kw)


def test_telemetry_where_on_fixture_db(telemetry_home):
    o = out(telemetry_home)
    # the only entry call has tool_schema_count 0: this is the shape of the #248 failure
    r = evaluate(tel("llm.call.completed", [("purpose", "==", "entry"), ("tool_schema_count", ">=", 1)]), o)
    assert not r.ok
    assert "0 of 2" in r.observed and "tool_schema_count seen" in r.observed
    assert evaluate(tel("llm.call.completed", [("purpose", "==", "entry")]), o).ok
    assert evaluate(tel("llm.call.completed", [("tool_schema_count", ">=", 3)]), o).ok


def test_telemetry_absent_present_and_min_count(telemetry_home):
    o = out(telemetry_home)
    assert evaluate(tel("agent.turn.failed", expect="absent"), o).ok
    assert not evaluate(tel("agent.turn.completed", expect="absent"), o).ok
    assert evaluate(tel("llm.call.completed", min_count=2), o).ok
    assert not evaluate(tel("llm.call.completed", min_count=3), o).ok


def test_telemetry_session_prefix_and_time_window(telemetry_home):
    o = out(telemetry_home)
    tool = tel("tool.execution.completed", [("tool_name", "==", "lookup_order")])
    assert evaluate(tool, o).ok
    tool.session_prefix = "sdk-tool-example"
    assert not evaluate(tool, o).ok  # that event belongs to another session
    tool.session_prefix = "other-session"
    assert evaluate(tool, o).ok
    late = out(telemetry_home, started_at=500.0, ended_at=510.0)
    assert not evaluate(tel("llm.call.completed"), late).ok  # outside the step's time window


def test_missing_database_is_reported(tmp_path):
    r = evaluate(tel("agent.turn.completed"), out(tmp_path))
    assert not r.ok and "no telemetry database" in r.observed
    assert evaluate(tel("agent.turn.failed", expect="absent"), out(tmp_path)).ok


def test_session_prefix_wildcards_are_escaped(telemetry_home):
    assert query_events(telemetry_home, "llm.call.completed", session_prefix="sdk%") == []
    assert len(query_events(telemetry_home, "llm.call.completed", session_prefix="sdk-tool")) == 2


def test_helpers(telemetry_home):
    assert event_counts(telemetry_home)["llm.call.completed"] == 2
    assert dig({"a": {"b": 3}}, "a.b") == 3 and dig({"a": 1}, "a.b") is None
    assert compare(2, ">=", 1) and not compare(None, ">=", 1) and compare("abc", "contains", "b")
    assert compare("x1", "matches", r"x\d") and not compare("a", ">", 1)
