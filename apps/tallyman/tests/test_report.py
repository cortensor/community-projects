from tallyman.models import Check, IssueCase, MergedPR, ProbeRun
from tallyman.report import comment_markdown
from tallyman.verdict import decide

CASE = IssueCase(number=857, title="t", url="u", acceptance_note="n", r_prev="0.1.24", r_fix="0.1.25",
                 merged_prs=[MergedPR(number=871, merge_sha="73bf8bdfd62c", first_release="0.1.25")])


def run(version, *checks):
    return ProbeRun(version=version, platform="Windows 11 (AMD64)", python="3.12.8", wheel_sha256="ab" * 32,
                    checks=[Check.model_validate(c) for c in checks])


def test_accepted_comment_names_both_releases_and_negative_control():
    v = decide(CASE, run("0.1.24", {"id": "c1", "pass": False, "bug_specific": True, "claim": "close removes temp root"}),
               run("0.1.25", {"id": "c1", "pass": True, "bug_specific": True, "claim": "close removes temp root"}),
               probe_sha256="cd" * 32)
    md = comment_markdown(v, CASE)
    assert "0.1.25 — PASS" in md
    assert "Negative control" in md and "openminion==0.1.24" in md
    assert "official PyPI wheel SHA256 `" + "ab" * 32 + "`" in md
    assert "| `c1` (defect) | close removes temp root | FAIL | PASS |" in md
    assert "tallyman replay 857" in md


def test_rejected_comment_lists_failing_check():
    v = decide(CASE, run("0.1.24", {"id": "c1", "pass": False, "bug_specific": True}, {"id": "c2", "pass": True}),
               run("0.1.25", {"id": "c1", "pass": True, "bug_specific": True},
                   {"id": "c2", "pass": False, "claim": "repeated close is safe", "observed": "PermissionError"}))
    md = comment_markdown(v, CASE)
    assert "FAIL — the published fix does not satisfy" in md
    assert "c2 fails on published 0.1.25" in md


def test_not_shipped_comment():
    case = CASE.model_copy(update={"r_fix": None, "not_shipped_reason": "merged but in no published release: #871"})
    md = comment_markdown(decide(case, None, None), case)
    assert "NOT SHIPPED" in md and "#871" in md
