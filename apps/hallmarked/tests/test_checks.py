import json

from conftest import finding

from hallmarked.checks import CHECKS_VERSION, check_finding, check_review, locate_quote, normalize
from hallmarked.models import FindingStatus
from hallmarked.rubric import CheckConfig


def run(snap, **ov): return check_finding(finding(**ov), 0, snap, CheckConfig())

def test_correct_finding_is_upheld(snap):            assert run(snap).status is FindingStatus.upheld
def test_whitespace_differences_ignored(snap):       assert run(snap, quote="value   =  compute_total()").status is FindingStatus.upheld
def test_missing_file_is_fabricated(snap):           assert run(snap, file="nope.py").status is FindingStatus.fabricated
def test_path_escape_is_fabricated(snap):
    r = run(snap, file="../../etc/passwd")
    assert r.status is FindingStatus.fabricated and r.outcomes[-1].name == "path_safe"
def test_line_beyond_file_is_fabricated(snap):       assert run(snap, line_start=40, line_end=41).status is FindingStatus.fabricated
def test_invented_quote_is_fabricated(snap):         assert run(snap, quote="value = fetch_remote_total()").status is FindingStatus.fabricated
def test_shifted_lines_are_misplaced_and_corrected(snap):
    r = run(snap, line_start=3, line_end=3)
    assert r.status is FindingStatus.misplaced and (r.corrected_line_start, r.corrected_line_end) == (2, 2)
def test_trivial_quote_is_unsupported(snap):         assert run(snap, quote="}").status is FindingStatus.unsupported
def test_unknown_symbol_is_fabricated(snap):         assert run(snap, symbols=["compute_total", "Agent.fly"]).status is FindingStatus.fabricated
def test_dotted_and_call_symbols(snap):              assert run(snap, symbols=["compute_total()"]).status is FindingStatus.upheld
def test_non_identifier_symbol_is_unsupported(snap): assert run(snap, symbols=["the retry loop"]).status is FindingStatus.unsupported
def test_outside_diff_needs_flag(snap):
    kw = dict(file="keep.py", line_start=1, line_end=1, quote="KEEP = 1", symbols=["KEEP"])
    assert run(snap, **kw).status is FindingStatus.unsupported
    assert run(snap, outside_diff=True, **kw).status is FindingStatus.upheld
def test_empty_severity_reason_is_unsupported(snap): assert run(snap, severity_reason="  ").status is FindingStatus.unsupported
def test_bad_patch_is_recorded_not_fatal(snap):
    r = run(snap, suggested_patch="--- a/keep.py\n+++ b/keep.py\n@@ -1 +1 @@\n-KEEP = 9\n+KEEP = 2\n")
    assert r.status is FindingStatus.upheld and r.patch_applies is False
def test_crlf_file_quote_matches(snap):
    assert run(snap, file="crlf.txt", line_start=1, line_end=2, quote="first line second line", symbols=[]).status is FindingStatus.upheld
def test_binary_file_does_not_crash(snap):
    assert run(snap, file="blob.bin", line_start=1, line_end=1, quote="anything long", symbols=[]).status in set(FindingStatus)

def test_review_counts_and_acceptance(snap, rubric):
    raw = json.dumps({"summary": "s", "no_issues_found": False,
                      "findings": [finding().model_dump(), finding(quote="value = fetch_remote_total()").model_dump()]})
    rc = check_review(raw, snap, rubric)
    assert (rc.passed, rc.fabricated) == (1, 1) and rc.mechanically_acceptable is False

def test_review_with_one_good_finding_is_acceptable(snap, rubric):
    raw = json.dumps({"summary": "s", "no_issues_found": False, "findings": [finding().model_dump()]})
    assert check_review(raw, snap, rubric).mechanically_acceptable is True

def test_no_issues_review_is_acceptable(snap, rubric):
    assert check_review('{"summary": "clean", "no_issues_found": true}', snap, rubric).mechanically_acceptable is True

def test_unparseable_review_is_recorded(snap, rubric):
    rc = check_review("I could not review this.", snap, rubric)
    assert rc.schema_valid is False and rc.schema_error and rc.mechanically_acceptable is False


# --- additions beyond the brief ---

def test_normalize_and_locate_quote():
    assert normalize("  a \t\n b  ") == "a b"
    assert locate_quote(["x", "  foo", "bar  ", "y"], "foo bar", 200) == (2, 3)
    assert locate_quote(["x"], "   ", 200) is None
    assert locate_quote(["a", "b", "c"], "a b c", 2) is None


def test_symbols_not_read_before_path_and_file_checks():
    class Spy:
        calls = []
        def tree(self): return frozenset({"a.py"})
        def read_lines(self, path): self.calls.append(path); return None
    s = Spy()
    for f in ("../../etc/passwd", "/etc/passwd", "nope.py"):
        assert check_finding(finding(file=f), 0, s, CheckConfig()).status is FindingStatus.fabricated
    assert s.calls == []


def test_misplaced_stays_misplaced_and_checks_continue(snap):
    r = run(snap, line_start=3, line_end=3, severity_reason="")
    assert r.status is FindingStatus.unsupported and r.corrected_line_start == 2


def test_good_patch_recorded(snap):
    r = run(snap, suggested_patch="--- a/keep.py\n+++ b/keep.py\n@@ -1 +1 @@\n-KEEP = 1\n+KEEP = 2\n")
    assert r.status is FindingStatus.upheld and r.patch_applies is True
    assert run(snap).patch_applies is None


def test_check_review_deterministic_and_never_raises(snap, rubric):
    raw = json.dumps({"summary": "s", "no_issues_found": False, "findings": [finding(line_start=3, line_end=3).model_dump()]})
    a, b = check_review(raw, snap, rubric), check_review(raw, snap, rubric)
    assert a == b and a.checks_version == CHECKS_VERSION and a.passed == 1
    for junk in ("", "null", "[]", "{", '{"summary": 1}', "\x00", "9" * 5000):
        assert check_review(junk, snap, rubric).schema_valid is False


def _plan_locate(lines, quote, max_window):
    q = normalize(quote)
    if not q:
        return None
    for start in range(len(lines)):
        for end in range(start, min(len(lines), start + max_window)):
            if q in normalize(" ".join(lines[start:end + 1])):
                while start < end and q in normalize(" ".join(lines[start + 1:end + 1])):
                    start += 1
                return (start + 1, end + 1)
    return None


def test_fabricated_quote_on_huge_file_is_fast():
    import time
    lines = [f"    value_{i} = compute_{i}(x, y)  # line {i}" for i in range(5000)]
    t = time.perf_counter()
    assert locate_quote(lines, "this text is not anywhere in the file", 20) is None
    assert time.perf_counter() - t < 2


def test_locate_quote_matches_original_algorithm_property():
    import random
    rng = random.Random(1234)
    words = ["a", "b", "ab", "x y", " ", "\t", "  ", "}", "foo", ""]
    for _ in range(400):
        lines = ["".join(rng.choice(words) for _ in range(rng.randint(0, 4))) for _ in range(rng.randint(0, 7))]
        text = "\n".join(lines)
        if text and rng.random() < 0.7:
            i = rng.randrange(len(text)); j = rng.randrange(i, len(text) + 1)
            quote = text[i:j]
        else:
            quote = "".join(rng.choice(words) for _ in range(rng.randint(0, 3)))
        mw = rng.randint(1, 5)
        assert locate_quote(lines, quote, mw) == _plan_locate(lines, quote, mw), (lines, quote, mw)


DUP_HEAD = {"d.py": "def first():\n    x = 1\n    return None\n\n\ndef second():\n    y = 2\n    return None\n"}


def _dup_snap(make_repo):
    from hallmarked.snapshot import GitSnapshot
    return GitSnapshot(*make_repo({"d.py": "def first():\n    pass\n"}, DUP_HEAD))


def _dup(snap, **ov):
    base = dict(file="d.py", quote="return None", symbols=[], line_start=1, line_end=1)
    base.update(ov)
    return check_finding(finding(**base), 0, snap, CheckConfig())


def test_nonunique_quote_at_wrong_lines_is_unsupported(make_repo):
    r = _dup(_dup_snap(make_repo))
    assert r.status is FindingStatus.unsupported
    assert r.corrected_line_start is None and r.corrected_line_end is None
    last = r.outcomes[-1]
    assert (last.name, last.passed) == ("quote_matches", False)
    assert last.detail == "quote not at stated lines and occurs 2 times in the file; cannot relocate"


def test_nonunique_quote_at_stated_lines_is_upheld(make_repo):
    snap = _dup_snap(make_repo)
    assert _dup(snap, line_start=3, line_end=3).status is FindingStatus.upheld
    assert _dup(snap, line_start=8, line_end=8).status is FindingStatus.upheld


def test_unique_quote_at_shifted_lines_still_misplaced(make_repo):
    r = _dup(_dup_snap(make_repo), quote="def second():")
    assert r.status is FindingStatus.misplaced and (r.corrected_line_start, r.corrected_line_end) == (6, 6)


def test_count_quote_occurrences_counts_overlaps():
    from hallmarked.checks import count_quote_occurrences
    assert count_quote_occurrences(["aaaa"], "aaa") == 2
    assert count_quote_occurrences(["x"], "  ") == 0
    assert count_quote_occurrences(["foo", "bar"], "foo bar") == 1
