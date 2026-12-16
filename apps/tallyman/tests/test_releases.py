from tallyman import releases
from tallyman.models import Comment, Thread

VERSIONS = ["0.1.23", "0.1.24", "0.1.25", "0.1.26"]
# sha -> first version that contains it
LANDED = {"aaa": "0.1.24", "bbb": "0.1.26", "ccc": None}


def fake_contains(sha, version):
    first = LANDED[sha]
    return first is not None and releases.vkey(version) >= releases.vkey(first)


def thread(comments=()):
    return Thread(number=9, title="t", url="u", body="original report",
                  comments=[Comment(author=a, created="2026-12-01", body=b) for a, b in comments])


def test_first_release_containing():
    assert releases.first_release_containing("aaa", VERSIONS, fake_contains) == "0.1.24"
    assert releases.first_release_containing("ccc", VERSIONS, fake_contains) is None


def test_case_uses_latest_release_over_all_prs():
    case = releases.case_from(thread(), [(1, "aaa"), (2, "bbb")], VERSIONS, fake_contains)
    assert (case.r_prev, case.r_fix) == ("0.1.25", "0.1.26")
    assert case.shipped


def test_case_not_shipped_when_any_pr_is_unreleased():
    case = releases.case_from(thread(), [(1, "aaa"), (3, "ccc")], VERSIONS, fake_contains)
    assert not case.shipped
    assert "#3" in case.not_shipped_reason


def test_case_without_merged_pr():
    case = releases.case_from(thread(), [], VERSIONS, fake_contains)
    assert case.not_shipped_reason == "no merged pull request is linked to this issue"


def test_acceptance_note_prefers_maintainer_release_comment():
    t = thread([("wireindevice", "Keep this issue OPEN awaiting published acceptance. After a containing release, verify X."),
                ("someone", "thanks"),
                ("wireindevice", "Merged #5 into dev.")])
    assert releases.acceptance_note(t).startswith("Keep this issue OPEN")


def test_acceptance_note_falls_back_to_body():
    assert releases.acceptance_note(thread([("someone", "hi")])) == "original report"


def test_maintainer_named_prs_win_over_mere_references():
    t = thread([("wireindevice", "Merged #1 into dev as `aaa` after all checks passed.")])
    case = releases.case_from(t, [(1, "aaa"), (2, "bbb")], VERSIONS, fake_contains)
    assert [m.number for m in case.merged_prs] == [1]
    assert (case.r_prev, case.r_fix) == ("0.1.23", "0.1.24")


def test_delivered_phrasings():
    for text, n in [("#728 is now merged into dev as `9482`", 728), ("PR #800 by @LBCron is delivered to dev", 800),
                    ("Merged #565 into dev", 565), ("#871 is merged into dev", 871), ("#942 is delivered to dev", 942)]:
        assert releases.delivered_pr_numbers(thread([("wireindevice", text)])) == {n}


DOCS_DIFF = """diff --git a/docs/system-operations.md b/docs/system-operations.md
index 1..2 100644
--- a/docs/system-operations.md
+++ b/docs/system-operations.md
@@ -1 +1 @@
-old
+new
diff --git a/tests/cli/test_operator_contract.py b/tests/cli/test_operator_contract.py
index 3..4 100644
"""
CODE_DIFF = DOCS_DIFF + """diff --git a/src/openminion/cli/debug.py b/src/openminion/cli/debug.py
index 5..6 100644
"""


def shipped_case(*prs):
    from tallyman.models import IssueCase, MergedPR
    return IssueCase(number=9, title="t", url="u", acceptance_note="n", r_prev="0.1.26", r_fix="0.1.27",
                     merged_prs=[MergedPR(number=p, merge_sha="abc", first_release="0.1.27") for p in prs])


def test_changed_files_from_a_unified_diff():
    assert releases.changed_files(CODE_DIFF) == [
        "docs/system-operations.md", "src/openminion/cli/debug.py", "tests/cli/test_operator_contract.py"]


def test_fix_outside_the_wheel_is_named():
    diffs = {1: DOCS_DIFF}
    assert releases.files_outside_wheel(shipped_case(1), diffs.__getitem__) == [
        "docs/system-operations.md", "tests/cli/test_operator_contract.py"]


def test_fix_touching_the_package_or_its_metadata_is_not_skipped():
    assert releases.files_outside_wheel(shipped_case(1, 2), {1: DOCS_DIFF, 2: CODE_DIFF}.__getitem__) is None
    meta = "diff --git a/pyproject.toml b/pyproject.toml\n"
    assert releases.files_outside_wheel(shipped_case(1), {1: meta}.__getitem__) is None


def test_unavailable_diff_never_skips_a_case():
    def boom(pr):
        raise releases.github.GitHubError("rate limited")
    assert releases.files_outside_wheel(shipped_case(1), boom) is None
    assert releases.files_outside_wheel(shipped_case(1), {1: ""}.__getitem__) is None
