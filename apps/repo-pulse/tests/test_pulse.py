import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from datetime import datetime, timezone
from repo_pulse import analyze, brief

NOW = datetime(2026, 12, 18, tzinfo=timezone.utc)
def snap(issues, pulls=None, rel=None, pushed="2026-12-17T00:00:00Z"):
    return {"repo": "x/y", "meta": {"full_name": "x/y", "stargazers_count": 10,
            "pushed_at": pushed}, "issues": issues, "pulls": pulls or [],
            "latest_release": rel}
def issue(n, created, updated, labels=()):
    return {"number": n, "created_at": created, "updated_at": updated,
            "labels": [{"name": l} for l in labels], "user": {"login": "a"}}

def test_healthy_scores_high():
    p = analyze(snap([issue(1, "2026-12-16T00:00:00Z", "2026-12-17T00:00:00Z", ["enhancement"])],
                     rel={"published_at": "2026-12-01T00:00:00Z"}), NOW)
    assert p["pulse_score"] >= 85 and p["grade"] == "A"

def test_stale_unlabeled_bugs_penalized():
    iss = [issue(i, "2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z", ["bug"] if i == 1 else [])
           for i in range(1, 11)]
    p = analyze(snap(iss, pushed="2026-06-01T00:00:00Z"), NOW)
    assert p["stale_issues"] == 10 and p["open_bugs"] == 1
    assert p["pulse_score"] < 55 and len(p["top_actions"]) >= 3

def test_prs_in_issues_excluded_and_merge_median():
    pr_issue = dict(issue(9, "2026-12-01T00:00:00Z", "2026-12-02T00:00:00Z"),
                    pull_request={"url": "u"})
    pulls = [{"created_at": "2026-12-01T00:00:00Z", "merged_at": "2026-12-03T00:00:00Z",
              "user": {"login": "b"}}]
    p = analyze(snap([pr_issue], pulls), NOW)
    assert p["open_issues"] == 0 and p["median_merge_days"] == 2

def test_brief_contains_score_and_actions():
    p = analyze(snap([]), NOW)
    b = brief(p)
    assert "REPO PULSE" in b and "TOP ACTIONS" in b
