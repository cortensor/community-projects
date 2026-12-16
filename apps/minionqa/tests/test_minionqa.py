"""MinionQA core tests — no model, no network (fake provider + fixtures)."""
from pathlib import Path

import pytest

from minionqa.cases import Case, CaseFileError, Expectation, ExpectedCall, load_suite
from minionqa.report import render_markdown, render_matrix, write_reports
from minionqa.runner import run_suite
from minionqa.trajectory import ToolCall, check_case

EXAMPLE = Path(__file__).parent.parent / "cases" / "example.yaml"


def make_case(**expect_kwargs) -> Case:
    return Case(id="t", prompt="p", expect=Expectation(**expect_kwargs))


# ---------- case file parsing ----------

def test_example_suite_loads():
    suite = load_suite(EXAMPLE)
    assert suite.name == "example"
    assert [c.id for c in suite.cases] == [
        "big-add", "big-multiply", "price-then-discount",
        "count-words", "no-tool-when-told", "missing-tool-trap",
    ]
    assert suite.cases[0].expect.tool_calls[0].args == {"a": 48291, "b": 73915}


def test_missing_file_and_bad_yaml(tmp_path):
    with pytest.raises(CaseFileError):
        load_suite(tmp_path / "nope.yaml")
    bad = tmp_path / "bad.yaml"
    bad.write_text("cases: [unclosed", encoding="utf-8")
    with pytest.raises(CaseFileError):
        load_suite(bad)


def test_duplicate_case_id_rejected(tmp_path):
    f = tmp_path / "dup.yaml"
    f.write_text(
        "cases:\n  - {id: a, prompt: x}\n  - {id: a, prompt: y}\n",
        encoding="utf-8",
    )
    with pytest.raises(CaseFileError, match="duplicate"):
        load_suite(f)


def test_case_without_prompt_rejected(tmp_path):
    f = tmp_path / "x.yaml"
    f.write_text("cases:\n  - {id: a}\n", encoding="utf-8")
    with pytest.raises(CaseFileError):
        load_suite(f)


# ---------- trajectory checking ----------

def test_exact_trajectory_passes():
    case = make_case(
        tool_calls=[ExpectedCall("add", {"a": 48291, "b": 73915})],
        answer_contains=["122206"], min_tool_calls=1,
    )
    verdict = check_case(
        case, [ToolCall("add", {"a": 48291, "b": 73915}, 122206)],
        "The sum is 122206.",
    )
    assert verdict.passed


def test_missing_tool_call_is_caught():
    """The core value: correct answer, no tool call -> FAIL with reason."""
    case = make_case(
        tool_calls=[ExpectedCall("add", {"a": 7, "b": 8})],
        answer_contains=["15"], min_tool_calls=1,
    )
    verdict = check_case(case, [], "7 + 8 = 15")
    assert not verdict.passed
    details = " ".join(c.detail for c in verdict.failures)
    assert "never happened" in details


def test_wrong_arguments_are_diffed():
    case = make_case(tool_calls=[ExpectedCall("add", {"a": 48291, "b": 73915})])
    verdict = check_case(case, [ToolCall("add", {"a": 48291, "b": 73916})], "")
    assert not verdict.passed
    assert "arg 'b'" in verdict.failures[0].detail
    assert "73916" in verdict.failures[0].detail


def test_numeric_args_match_across_types():
    case = make_case(tool_calls=[ExpectedCall("add", {"a": 7, "b": 8})])
    assert check_case(case, [ToolCall("add", {"a": "7", "b": 8.0})], "").passed


def test_ordered_subsequence_allows_extra_calls():
    case = make_case(tool_calls=[
        ExpectedCall("lookup_price", {"item": "widget-pro"}),
        ExpectedCall("apply_discount", {"price": 1299, "percent": 15}),
    ])
    trajectory = [
        ToolCall("count_words", {"text": "x"}),
        ToolCall("lookup_price", {"item": "widget-pro"}, 1299),
        ToolCall("apply_discount", {"price": 1299, "percent": 15}, 1104.15),
    ]
    assert check_case(case, trajectory, "").passed


def test_out_of_order_fails_subsequence():
    case = make_case(tool_calls=[
        ExpectedCall("lookup_price", {}),
        ExpectedCall("apply_discount", {}),
    ])
    trajectory = [ToolCall("apply_discount", {}), ToolCall("lookup_price", {})]
    assert not check_case(case, trajectory, "").passed


def test_exact_order_rejects_extra_calls():
    case = make_case(
        tool_calls=[ExpectedCall("add", {"a": 1, "b": 2})], exact_order=True
    )
    trajectory = [ToolCall("add", {"a": 1, "b": 2}), ToolCall("add", {"a": 3, "b": 4})]
    assert not check_case(case, trajectory, "").passed


def test_arg_matchers():
    case = make_case(tool_calls=[ExpectedCall("count_words", {
        "text": {"contains": "quick brown"},
    }), ExpectedCall("apply_discount", {
        "price": {"approx": 1104.15, "tol": 0.5},
        "percent": {"regex": "^15"},
        "note": {"any": True},
    })])
    trajectory = [
        ToolCall("count_words", {"text": "the quick brown fox"}),
        ToolCall("apply_discount",
                 {"price": 1104.2, "percent": "15%", "note": "whatever"}),
    ]
    assert check_case(case, trajectory, "").passed


def test_call_count_bounds():
    case = make_case(max_tool_calls=0, answer_contains=["5"])
    assert check_case(case, [], "5").passed
    verdict = check_case(case, [ToolCall("add", {"a": 2, "b": 3})], "5")
    assert not verdict.passed


def test_answer_contains_tolerates_thousands_separator():
    case = make_case(answer_contains=["122206"])
    assert check_case(case, [], "total: 122,206 USD").passed
    assert not check_case(case, [], "total: 122207").passed


def test_answer_not_contains():
    case = make_case(answer_not_contains=["error"])
    assert check_case(case, [], "all good").passed
    assert not check_case(case, [], "an error occurred").passed


# ---------- runner (fake) + reports ----------

def test_fake_provider_runs_full_suite(tmp_path):
    suite = load_suite(EXAMPLE)
    results = run_suite(suite, ["fake"], tmp_path)
    assert len(results) == 6
    assert all(r.passed for r in results)
    assert all(r.metadata.get("scripted") for r in results)


def test_only_filter(tmp_path):
    suite = load_suite(EXAMPLE)
    results = run_suite(suite, ["fake"], tmp_path, only={"big-add"})
    assert [r.case_id for r in results] == ["big-add"]


def test_matrix_and_reports(tmp_path):
    suite = load_suite(EXAMPLE)
    results = run_suite(suite, ["fake"], tmp_path, only={"big-add", "count-words"})
    matrix = render_matrix(suite, results)
    assert "| big-add | PASS" in matrix
    md = render_markdown(suite, results)
    assert "Cross-provider consistency matrix" in md
    assert "add(a=48291, b=73915)" in md
    md_path, json_path = write_reports(suite, results, tmp_path / "out")
    assert md_path.exists() and json_path.exists()
    import json
    payload = json.loads(json_path.read_text(encoding="utf-8"))
    assert payload["passed"] == payload["total"] == 2
