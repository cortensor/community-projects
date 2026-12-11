import json

from hallmarked.merge import (MergedInput, job_status, merge_findings, render_final_review,
                              review_accepted)
from hallmarked.models import Finding, Review


def f(file="a.py", s=10, e=12, quote="x = foo(bar)", claim="bug", sev="major"):
    return Finding(file=file, line_start=s, line_end=e, quote=quote, claim=claim, severity=sev)


def item(w, fi, rng=(10, 12), outcome="upheld_by_judges", attempt=1, idx=0):
    return MergedInput(w, attempt, idx, fi, rng, outcome)


def test_same_issue_different_quotes_and_ranges_merged():
    a = item("w1", f(quote="x = foo(bar)", sev="minor", claim="first"), (10, 12))
    b = item("w2", f(quote="y = 1; x = foo(bar) # c", sev="critical", claim="second"), (12, 14))
    out = merge_findings([a, b])
    assert len(out) == 1
    m = out[0]
    assert m.found_by == ["w1", "w2"]
    assert m.severity == "critical" and m.claim == "first"


def test_token_overlap_merges_without_containment():
    a = item("w1", f(quote="alpha beta gamma delta epsilon"))
    b = item("w2", f(quote="alpha beta gamma zeta eta theta iota"))  # 3/5 = 0.6
    assert len(merge_findings([a, b])) == 1


def test_different_issues_same_lines_kept_apart():
    a = item("w1", f(quote="alpha beta gamma"))
    b = item("w2", f(quote="one two three four"))
    assert len(merge_findings([a, b])) == 2


def test_different_file_or_no_overlap_apart():
    a = item("w1", f())
    assert len(merge_findings([a, item("w2", f(file="b.py"))])) == 2
    assert len(merge_findings([a, item("w2", f(), (20, 22))])) == 2


def test_transitive_and_excluded():
    a = item("w1", f(quote="aa bb cc dd ee"), (1, 5))
    b = item("w2", f(quote="aa bb cc xx yy"), (5, 9))
    c = item("w3", f(quote="aa bb cc xx yy qq"), (9, 12))
    d = item("w4", f(quote="aa bb cc dd ee"), (1, 5), outcome="disputed")
    e = item("w5", f(quote="aa bb cc dd ee"), (1, 5), outcome="rejected_by_judges")
    out = merge_findings([a, b, c, d, e])
    assert len(out) == 1 and out[0].found_by == ["w1", "w2", "w3"]
    assert merge_findings([d, e]) == []


def test_human_upheld_included():
    assert len(merge_findings([item("w1", f(), outcome="upheld_by_human")])) == 1


def test_review_accepted():
    ok = Review(summary="s", no_issues_found=False, findings=[f()])
    assert review_accepted(ok, ["upheld_by_judges"], False, fabricated=0)
    assert not review_accepted(ok, ["rejected_by_judges"], False, fabricated=0)
    assert not review_accepted(ok, ["upheld_by_judges"], False, fabricated=1)
    clean = Review(summary="s", no_issues_found=True)
    assert review_accepted(clean, [], False, fabricated=0)
    assert not review_accepted(clean, [], True, fabricated=0)
    assert not review_accepted(clean, [], False, fabricated=1)


def test_fabricated_is_required():
    import pytest
    ok = Review(summary="s", no_issues_found=False, findings=[f()])
    with pytest.raises(TypeError):
        review_accepted(ok, ["upheld_by_judges"], False)  # type: ignore[call-arg]


def test_short_containment_does_not_merge():
    a = item("w1", f(quote="return"))
    b = item("w2", f(quote="returned value = compute()"))
    assert len(merge_findings([a, b])) == 2


def test_chain_merges_with_union_range():
    a = item("w1", f(quote="aa bb cc dd ee"), (1, 5))
    b = item("w2", f(quote="aa bb cc xx yy"), (5, 9))
    c = item("w3", f(quote="aa bb cc xx yy qq"), (9, 12))
    out = merge_findings([a, b, c])
    assert len(out) == 1
    assert (out[0].line_start, out[0].line_end) == (1, 12)


def test_job_status_precedence():
    k = dict(blocked=False, budget_exceeded=False, any_disputed=False,
             any_review_accepted=True, final_review_written=True)
    assert job_status(**k) == "accepted"
    assert job_status(**{**k, "any_disputed": True}) == "disputed"
    assert job_status(**{**k, "any_disputed": True, "budget_exceeded": True}) == "budget_exceeded"
    assert job_status(**{**k, "budget_exceeded": True, "blocked": True}) == "blocked"
    assert job_status(**{**k, "final_review_written": False}) == "rejected"
    assert job_status(**{**k, "any_review_accepted": False}) == "rejected"


def test_render_deterministic():
    items = [item("w2", f(quote="q one", sev="nit")), item("w1", f(file="b.py", quote="zz"), (10, 12))]
    meta = {"id": "j1", "target": "t", "status": "accepted"}
    r1 = render_final_review(merge_findings(items), meta)
    r2 = render_final_review(merge_findings(items), dict(meta))
    assert r1 == r2
    assert json.dumps(r1[0], sort_keys=True) == json.dumps(r2[0], sort_keys=True)
    assert "a.py:10-12" in r1[1] and "found by" in r1[1] and "w2" in r1[1]
    assert r1[0]["job"] == meta


# -- final fix I3: one finding per worker per group, every claim kept, short quotes never merge ------

def test_two_workers_same_quote_different_claims_keep_both_claims():
    a = item("w1", f(quote="x = foo(bar)", claim="foo is called without a timeout"))
    b = item("w2", f(quote="x = foo(bar)", claim="bar may be None here"))
    (m,) = merge_findings([a, b])
    assert m.claims == [{"worker": "w1", "claim": "foo is called without a timeout"},
                        {"worker": "w2", "claim": "bar may be None here"}]
    data, text = render_final_review([m], {"id": "j"})
    assert data["findings"][0]["claims"] == m.claims
    assert "foo is called without a timeout" in text and "bar may be None here" in text


def test_claims_follow_roster_order_not_alphabetical():
    a = item("zeta", f(claim="first in roster"))
    b = item("alpha", f(claim="second in roster"))
    (m,) = merge_findings([a, b])
    assert [c["worker"] for c in m.claims] == ["zeta", "alpha"]


def test_same_worker_same_line_two_findings_stay_separate():
    a = item("w1", f(quote="x = foo(bar)", claim="no timeout"), idx=0)
    b = item("w1", f(quote="x = foo(bar)", claim="bar unchecked"), idx=1)
    out = merge_findings([a, b])
    assert len(out) == 2 and [m.claims[0]["claim"] for m in out] == ["no timeout", "bar unchecked"]


def test_same_worker_never_joined_through_another_worker():
    a = item("w1", f(quote="x = foo(bar)", claim="one"), idx=0)
    b = item("w2", f(quote="x = foo(bar)", claim="two"))
    c = item("w1", f(quote="x = foo(bar)", claim="three"), idx=1)
    out = merge_findings([a, b, c])
    assert len(out) == 2
    assert all(len({x["worker"] for x in m.claims}) == len(m.claims) for m in out)


def test_short_quote_inside_longer_one_does_not_merge():
    a = item("w1", f(quote="return x"))
    b = item("w2", f(quote="return x + y"))  # token overlap 2/2, but "return x" is under 12 chars
    assert len(merge_findings([a, b])) == 2
