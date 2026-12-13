import json
from types import SimpleNamespace

import pytest

from scope_audit.cli import main
from scope_audit.judge import OpenMinionJudge, ToolReview, build_prompt, parse_review, reconcile
from scope_audit.scan import scan_source


PAYLOAD = {
    "tool": "f",
    "verdict": "under_declared",
    "rationale": "Line 4 writes a file.",
    "evidence_lines": [4],
    "hidden_effects": ["file write"],
    "recommended_decorator": "@tool()",
}


@pytest.mark.parametrize("wrap", [
    lambda p: p,
    json.dumps,
    lambda p: "```JSON\n" + json.dumps(p) + "\n```",
    lambda p: json.dumps(json.dumps(p)),
    lambda p: {"RESULT": json.dumps({"Output": json.dumps(p)})},
    lambda p: "openminion: ```json\n" + json.dumps(p) + "\n```",
    lambda p: ToolReview(**p),
])
def test_response_encodings(wrap):
    assert parse_review(wrap(PAYLOAD), "f").model_dump() == PAYLOAD


@pytest.mark.parametrize("reason", ["rationale", "reason", "explanation"])
@pytest.mark.parametrize("lines", ["evidence_lines", "lines", "evidence"])
def test_case_insensitive_aliases(reason, lines):
    payload = {key.upper(): value for key, value in PAYLOAD.items()
               if key not in {"rationale", "evidence_lines"}}
    payload[reason.upper()] = PAYLOAD["rationale"]
    payload[lines.upper()] = ["4"]
    payload["VERDICT"] = "UNDER_DECLARED"
    assert parse_review(payload, "f").model_dump() == PAYLOAD


def test_canonical_fields_take_precedence():
    payload = dict(PAYLOAD, reason="wrong", lines=[999])
    assert parse_review(payload, "f").model_dump() == PAYLOAD


@pytest.mark.parametrize("payload", [
    "not JSON", "[]", '{"verdict":',
    {"tool": "f", "verdict": "under_declared", "explanation": "line 4 writes"},
    dict(PAYLOAD, rationale=""), dict(PAYLOAD, verdict="unsafe"),
    dict(PAYLOAD, evidence_lines=["not a line"]),
    dict(PAYLOAD, evidence_lines=[{"line": 4}]),
])
def test_invalid_or_incomplete_responses(payload):
    with pytest.raises(ValueError):
        parse_review(payload, "f")


def test_empty_evidence_is_not_invented():
    assert parse_review(dict(PAYLOAD, evidence_lines=[]), "f").evidence_lines == []


def test_nested_limit():
    value = PAYLOAD
    for _ in range(10):
        value = {"output": value}
    with pytest.raises(ValueError, match="deeply"):
        parse_review(value, "f")


@pytest.fixture
def decl():
    return scan_source("@tool(min_scope='READ_ONLY')\ndef f():\n    'doc'\n    open('x', 'w')\n", "f.py")[0]


def make_judge(monkeypatch, result, tmp_path):
    import openminion

    def agent(**kwargs):
        assert kwargs["output_type"] is str
        return SimpleNamespace(run=lambda *args, **kw: result)

    monkeypatch.setattr(openminion, "Agent", agent)
    return OpenMinionJudge(debug_raw=tmp_path)


def test_raw_text_preserves_fields_lost_by_sdk(monkeypatch, tmp_path, decl):
    payload = dict(PAYLOAD)
    payload["explanation"] = payload.pop("rationale")
    raw = "```json\n" + json.dumps(payload) + "\n```"
    result = SimpleNamespace(text=raw, output=ToolReview(tool="wrong", verdict="under_declared"),
                             run_id="r", session_id="s", metadata={}, stats={})
    judge = make_judge(monkeypatch, result, tmp_path)
    assert judge.review(decl, []).model_dump() == PAYLOAD
    assert judge.runs[0]["status"] == "ok"
    assert (tmp_path / "0001.txt").read_text(encoding="utf-8") == raw


@pytest.mark.parametrize("output", [PAYLOAD, json.dumps(PAYLOAD), ToolReview(**PAYLOAD)])
def test_structured_output_fallback(monkeypatch, tmp_path, decl, output):
    result = SimpleNamespace(output=output, run_id="r", session_id="s", metadata={}, stats={})
    judge = make_judge(monkeypatch, result, tmp_path)
    assert judge.review(decl, []).model_dump() == PAYLOAD


def test_invalid_output_is_not_ok(monkeypatch, tmp_path, decl):
    judge = make_judge(monkeypatch, SimpleNamespace(text='{"tool":"f","verdict":"under_declared"}'), tmp_path)
    assert judge.review(decl, []).verdict == "unclear"
    assert judge.runs[0]["status"] == "invalid_output"


def test_prompt_requests_full_contract(decl):
    prompt = build_prompt(decl, [])
    for key in PAYLOAD:
        assert key in prompt
    assert "All six fields are required" in prompt


def test_alias_evidence_promotes_model_concern(decl):
    review = parse_review({"verdict": "under_declared", "reason": "Line 4 writes.", "lines": [4, 999]}, "f")
    review, findings, notes = reconcile(decl, [], review)
    assert review.evidence_lines == [4]
    assert notes["dropped_lines"] == [999]
    assert [finding.rule for finding in findings] == ["SA100"]


def test_cli_debug_raw(monkeypatch, tmp_path, capsys):
    import openminion

    class Agent:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def run(self, *args, **kwargs):
            return SimpleNamespace(text=json.dumps(PAYLOAD), run_id="r", session_id="s", metadata={}, stats={})

    monkeypatch.setattr(openminion, "Agent", Agent)
    source = tmp_path / "f.py"
    source.write_text("@tool(min_scope='READ_ONLY')\ndef f():\n    'doc'\n    open('x', 'w')\n", encoding="utf-8")
    out = tmp_path / "out"
    raw = tmp_path / "raw"
    assert main([str(source), "--out", str(out), "--debug-raw", str(raw), "--fail-on", "none"]) == 0
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["reviews"]["f.py:f"] == PAYLOAD
    assert json.loads((raw / "0001.txt").read_text(encoding="utf-8")) == PAYLOAD
    capsys.readouterr()
