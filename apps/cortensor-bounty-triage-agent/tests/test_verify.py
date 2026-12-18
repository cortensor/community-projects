"""The review command must distinguish portability skips from evidence drift."""

import platform

import pytest
import verify


def matrix():
    rows = (verify.ROOT / "sdk-checks.txt").read_text(encoding="utf8").splitlines()
    rows[0] = f"{platform.system()} {platform.python_version()}"
    return rows


def test_only_timezone_can_be_skipped():
    rows = matrix()
    full = verify.check_output("sdk-checks.txt", "\n".join(rows))
    start = rows.index(verify.ZONE_HEADER)
    rows[start : start + 2] = [verify.SKIP]
    portable = verify.check_output("sdk-checks.txt", "\r\n".join(rows))
    assert full - portable == {1240}
    assert len(portable) == 9


def test_unexpected_sdk_change_fails_with_diff():
    rows = matrix()
    pos = next(i for i, line in enumerate(rows) if line.startswith("#1237 DIFF"))
    rows[pos] = "#1237 MATCH"
    with pytest.raises(ValueError, match=r"\+#1237 MATCH"):
        verify.check_output("sdk-checks.txt", "\n".join(rows))


def test_truncated_review_run_fails():
    text = (verify.ROOT / "pr-review-checks.txt").read_text(encoding="utf8")
    with pytest.raises(ValueError, match="recorded/pr-review-checks.txt"):
        verify.check_output("pr-review-checks.txt", "\n".join(text.splitlines()[:-1]))


def test_duplicate_final_run_is_not_counted_twice(monkeypatch):
    rows = verify.demo()
    rows[0]["runtime"]["turns"][-1]["run_id"] = rows[1]["runtime"]["turns"][-1][
        "run_id"
    ]
    monkeypatch.setattr(verify, "demo", lambda: rows)
    with pytest.raises(ValueError, match="Repeated final run ID"):
        verify.main()


def test_assignment_comparison_rejects_a_changed_discussion_even_if_verdict_matches():
    rows = verify.rank(verify.demo())
    verify.check_assignment_pairs(rows)
    next(r for r in rows if r["number"] == 1269)["comments"] = 1
    with pytest.raises(ValueError, match="comparison changed for #1269"):
        verify.check_assignment_pairs(rows)


@pytest.mark.parametrize("field", ["model", "title"])
def test_suggestion_comparison_requires_matching_inputs(field):
    old = verify.load_records(verify.ROOT / "assigned")
    new = verify.load_records(verify.ROOT / "suggestions")
    record = next(d for d in new if d["issue"]["issue_number"] == 1269)
    record["runtime" if field == "model" else "issue"][field] = "changed"
    with pytest.raises(ValueError, match="Comparison inputs changed for #1269"):
        verify.check_suggestions(old, new)


def test_wrong_sdk_has_a_recovery_command(monkeypatch):
    monkeypatch.setattr(verify, "version", lambda package: "0.1.27+fixture")
    with pytest.raises(SystemExit, match=r"openminion 0.1.27\+fixture.*pip install"):
        verify.check_environment()


def test_missing_sdk_has_a_recovery_command(monkeypatch):
    def missing(package):
        raise verify.PackageNotFoundError(package)

    monkeypatch.setattr(verify, "version", missing)
    with pytest.raises(SystemExit, match=r"Missing openminion.*pip install"):
        verify.check_environment()


@pytest.mark.parametrize("number,state", [(610, "open"), (609, "merged")])
def test_overlap_requires_the_recorded_pr_even_if_action_is_unchanged(number, state):
    rows = verify.rank(verify.demo())
    overlap = verify.load_records(verify.ROOT / "overlap")
    overlap[0]["timeline"]["references"] = [{"number": number, "state": state}]
    assert verify.rank(overlap)[0]["action"] == "Coordinate"
    with pytest.raises(ValueError, match="open PR #609"):
        verify.check_decisions(rows, overlap)
