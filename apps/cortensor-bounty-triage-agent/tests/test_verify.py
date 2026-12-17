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
