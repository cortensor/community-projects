import json
from pathlib import Path

import yaml

from hallmarked.judging import chunk_findings, judge_message, parse_verdict
from hallmarked.models import Finding

QUESTIONS = ["Does the claim follow?", "Is the severity justified?", "Is it actionable?"]


def finding(i=0, claim="the loop never ends"):
    return Finding(file=f"src/f{i}.py", line_start=3, line_end=4, quote=f"while True: pass  # {i}",
                   claim=claim, severity="major", severity_reason="hangs", symbols=["run"])


def entry(index, n=3, overall="uphold"):
    return {"finding_index": index, "overall": overall,
            "criteria": [{"result": "pass", "reason": "ok"}] * n}


def test_valid_verdict_parses():
    got, err = parse_verdict(json.dumps({"verdicts": [entry(0), entry(2)]}), [0, 1, 2], 3)
    assert err is None and sorted(got) == [0, 2] and got[0].overall == "uphold"


def test_prose_around_json_rejected():
    got, err = parse_verdict("Sure:\n" + json.dumps({"verdicts": [entry(0)]}), [0], 3)
    assert got == {} and "JSON" in err


def test_unknown_index_dropped_and_noted():
    got, err = parse_verdict(json.dumps({"verdicts": [entry(0), entry(9)]}), [0, 1], 3)
    assert list(got) == [0] and "unknown finding_index" in err and "9" not in err


def test_wrong_criteria_length_dropped():
    got, err = parse_verdict(json.dumps({"verdicts": [entry(0, n=2), entry(1)]}), [0, 1], 3)
    assert list(got) == [1] and "criteria length" in err


def test_missing_index_absent():
    got, err = parse_verdict(json.dumps({"verdicts": [entry(0)]}), [0, 1], 3)
    assert 1 not in got and err is None


def test_duplicate_index_dropped_entirely():
    a, b = entry(0), entry(0, overall="reject")
    got, err = parse_verdict(json.dumps({"verdicts": [a, b, entry(1)]}), [0, 1], 3)
    assert list(got) == [1] and "1 verdict index(es) dropped: duplicate finding_index" in err
    got, err = parse_verdict(json.dumps({"verdicts": [entry(0, n=2), entry(0)]}), [0], 3)
    assert got == {} and "duplicate" in err


def test_uphold_with_failed_criterion_dropped():
    bad = entry(0)
    bad["criteria"] = [{"result": "fail", "reason": "r"}] * 3
    got, err = parse_verdict(json.dumps({"verdicts": [bad, entry(1)]}), [0, 1], 3)
    assert list(got) == [1] and "1 verdict(s) dropped: uphold with a failed criterion" in err
    ok = {**bad, "overall": "reject"}
    assert 0 in parse_verdict(json.dumps({"verdicts": [ok]}), [0], 3)[0]


def test_truncation_line_only_when_clipped():
    assert "[truncated]" not in judge_message([(0, finding(0))], QUESTIONS)
    big = Finding(file="a.py", line_start=1, line_end=2, quote="q" * 5000, claim="c",
                  severity="minor", severity_reason="r")
    msg = judge_message([(0, big)], QUESTIONS)
    assert "Some text below was truncated; see [truncated] markers." in msg


def test_schema_errors_stable_and_value_free():
    bad = {"verdicts": [{**entry(0), "overall": "SECRET-VALUE"}]}
    got, err = parse_verdict(json.dumps(bad), [0], 3)
    assert got == {} and "verdicts.0.overall" in err and "SECRET-VALUE" not in err
    extra = {"verdicts": [entry(0)], "x": 1}
    assert parse_verdict(json.dumps(extra), [0], 3)[0] == {}
    assert parse_verdict("[]", [0], 3)[1].endswith("top level is list")
    neg = {"verdicts": [entry(-1)]}
    assert parse_verdict(json.dumps(neg), [0], 3)[0] == {}


def test_judge_message_deterministic_and_anonymous():
    items = [(0, finding(0)), (4, finding(4))]
    m1, m2 = judge_message(items, QUESTIONS), judge_message(list(items), QUESTIONS)
    assert m1 == m2
    assert "Finding 4" in m1 and "src/f4.py" in m1 and "lines: 3-4" in m1
    assert "the loop never ends" in m1 and "severity: major" in m1 and "symbols: run" in m1
    assert "3. Is it actionable?" in m1 and m1.rstrip().endswith("Reply with only the verdict JSON.")
    for leak in ("worker", "model", "openai", "anthropic", "gpt", "claude"):
        assert leak not in m1.lower()


def test_chunking_under_limit_loses_nothing():
    items = [(i, finding(i, claim="x" * 1500)) for i in range(40)]
    chunks = chunk_findings(items, QUESTIONS)
    assert len(chunks) > 1
    assert all(len(judge_message(c, QUESTIONS)) < 12000 for c in chunks)
    assert [i for c in chunks for i, _ in c] == list(range(40))


def test_oversized_finding_is_clipped_under_limit():
    big = Finding(file="a.py", line_start=1, line_end=2, quote="q" * 50000, claim="c" * 50000,
                  severity="minor", severity_reason="r" * 50000, symbols=["s" * 50000])
    chunks = chunk_findings([(0, big), (1, big)], QUESTIONS)
    assert [i for c in chunks for i, _ in c] == [0, 1]
    assert all(len(judge_message(c, QUESTIONS)) < 12000 for c in chunks)


def test_judge_skill_file():
    text = Path("rubrics/code-review/judge/SKILL.md").read_text()
    head = yaml.safe_load(text.split("---")[1])
    assert head["name"] == "hallmarked-code-review-judge" and head["description"]
    for needle in ("finding_index", "criteria", "overall", "uphold", "reject", "unsure",
                   "only if no criterion is `fail`", "[truncated]", "Reply with only the verdict JSON"):
        assert needle in text
