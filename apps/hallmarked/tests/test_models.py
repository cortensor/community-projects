import json

from hallmarked.models import Severity, parse_review

VALID = {"summary": "s", "no_issues_found": False, "findings": [{
    "file": "a.py", "line_start": 2, "line_end": 3, "quote": "x = compute()",
    "claim": "c", "severity": "major", "severity_reason": "r"}]}


def test_parse_valid_review():
    review, err = parse_review(json.dumps(VALID))
    assert err is None and review.findings[0].severity is Severity.major


def test_parse_rejects_prose_around_json():
    review, err = parse_review("Here is my review:\n" + json.dumps(VALID))
    assert review is None and "JSON" in err


def test_parse_rejects_top_level_list():
    review, err = parse_review("[]")
    assert review is None and err


def test_no_issues_with_findings_is_invalid():
    review, err = parse_review(json.dumps({**VALID, "no_issues_found": True}))
    assert review is None and "no_issues_found" in err


def test_line_end_before_start_is_invalid():
    bad = json.loads(json.dumps(VALID)); bad["findings"][0]["line_end"] = 1
    assert parse_review(json.dumps(bad))[0] is None


def test_unknown_field_is_invalid():
    bad = json.loads(json.dumps(VALID)); bad["findings"][0]["confidence"] = 0.9
    assert parse_review(json.dumps(bad))[0] is None


def test_no_issues_true_with_no_findings_is_valid():
    review, err = parse_review('{"summary": "clean", "no_issues_found": true}')
    assert err is None and review.findings == []


def test_schema_error_is_stable_text():
    _, e = parse_review('{"summary": "s",\n "x"}')
    assert e == "not a single JSON object: invalid JSON at line 2 column 5"
    for raw, kind in (("[]", "list"), ('"s"', "str"), ("1", "int"), ("1.5", "float"),
                      ("true", "bool"), ("null", "null")):
        assert parse_review(raw)[1] == f"not a single JSON object: top level is {kind}"
    assert parse_review("[" * 100000)[1] == "not a single JSON object: nesting too deep"
    assert parse_review("1" * 20000)[1] == "not a single JSON object: number too large"


def test_validation_error_text_is_deterministic_and_has_no_values():
    _, e = parse_review(json.dumps({"summary": "SECRETVALUE", "no_issues_found": "SECRETVALUE2",
                                    "findings": [{"file": 3}], "extra": 1}))
    assert "SECRETVALUE" not in e and "http" not in e and "pydantic" not in e
    assert e == parse_review(json.dumps({"summary": "other", "no_issues_found": "other2",
                                         "findings": [{"file": 3}], "extra": 1}))[1]
    assert "no_issues_found: bool_parsing" in e and "findings.0.file: string_type" in e
    assert "extra: extra_forbidden" in e
    _, e2 = parse_review(json.dumps({"summary": "s", "no_issues_found": True, "findings": [
        {"file": "a", "line_start": 1, "line_end": 1, "quote": "q", "claim": "c", "severity": "nit"}]}))
    assert "no_issues_found is true but findings is not empty" in e2
