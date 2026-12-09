from pathlib import Path

import pytest

from smokejack.checks import CheckFileError, load_checks, parse_checks

ROOT = Path(__file__).resolve().parents[1]


def step(**over):
    base = {"id": "s1", "command": ["python", "x.py"],
            "assert": [{"kind": "exit_code", "equals": 0}]}
    base.update(over)
    return base


def test_shipped_check_file_loads_and_covers_required_examples():
    checks = load_checks(ROOT / "checks" / "openminion.toml")
    ids = {s.id for s in checks.steps}
    assert {"doctor_check_turn", "quickstart", "tool_agent", "structured_output", "sessions",
            "delegation_handoff", "error_handling"} <= ids
    assert checks.repo == "openminion/openminion"
    assert all(s.timeout <= 600 for s in checks.steps)


def test_parse_minimal_step_defaults():
    c = parse_checks({"step": [step()]})
    s = c.steps[0]
    assert (s.cwd, s.timeout, s.uses_model) == (".", 300, True)
    assert s.assertions[0].describe() == "exit code == 0"


def test_telemetry_assertion_parsing():
    c = parse_checks({"step": [step(**{"assert": [{
        "kind": "telemetry", "event": "llm.call.completed", "min_count": 2,
        "where": [{"field": "tool_schema_count", "op": ">=", "value": 1}]}]})]})
    a = c.steps[0].assertions[0]
    assert a.where[0].op == ">=" and a.min_count == 2
    assert "tool_schema_count >= 1" in a.describe()


@pytest.mark.parametrize("data, message", [
    ({}, "no .*step"),
    ({"step": [{"command": ["x"]}]}, "missing required field 'id'"),
    ({"step": [step(), step()]}, "duplicate step id"),
    ({"step": [step(command=[])]}, "non-empty list"),
    ({"step": [step(timeout=0)]}, "positive"),
    ({"step": [step(**{"assert": []})]}, "at least one assertion"),
    ({"step": [step(**{"assert": [{"kind": "vibes"}]})]}, "unknown kind"),
    ({"step": [step(**{"assert": [{"kind": "stdout"}]})]}, "matches"),
    ({"step": [step(**{"assert": [{"kind": "stdout", "matches": "("}]})]}, "bad regex"),
    ({"step": [step(**{"assert": [{"kind": "telemetry", "event": "e", "expect": "maybe"}]})]}, "'expect'"),
    ({"step": [step(**{"assert": [{"kind": "telemetry", "event": "e",
                                   "where": [{"field": "a", "op": "~", "value": 1}]}]})]}, "unknown op"),
])
def test_parse_errors_name_the_problem(data, message):
    with pytest.raises(CheckFileError, match=message):
        parse_checks(data)


def test_load_errors(tmp_path):
    with pytest.raises(CheckFileError, match="not found"):
        load_checks(tmp_path / "nope.toml")
    bad = tmp_path / "bad.toml"
    bad.write_text("this is = = not toml")
    with pytest.raises(CheckFileError, match="invalid TOML"):
        load_checks(bad)
