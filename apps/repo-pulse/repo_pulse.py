#!/usr/bin/env python3
"""repo-pulse: GitHub repo health -> action brief, as an OpenMinion agent.

Deterministic layer computes every number (issue age, staleness, label
coverage, PR throughput, contributor concentration, release recency) and
a 0-100 pulse score. The OpenMinion Agent only narrates over that fixed
table via read-only tools, so a small/free model cannot invent metrics.

Usage:
  python repo_pulse.py --repo owner/name          # live GitHub public API
  python repo_pulse.py --snapshot samples/snapshot.json
  python repo_pulse.py --repo owner/name --agent  # OpenMinion narration
"""
import argparse, json, sys, urllib.request
from collections import Counter
from datetime import datetime, timezone

API = "https://api.github.com"

def _get(url):
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json",
                                                "User-Agent": "repo-pulse"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)

def fetch_snapshot(repo):
    meta = _get(f"{API}/repos/{repo}")
    issues = _get(f"{API}/repos/{repo}/issues?state=open&per_page=100")
    pulls = _get(f"{API}/repos/{repo}/pulls?state=closed&per_page=50")
    try:
        release = _get(f"{API}/repos/{repo}/releases/latest")
    except Exception:
        release = None
    return {"repo": repo, "fetched_at": datetime.now(timezone.utc).isoformat(),
            "meta": {k: meta.get(k) for k in ("full_name", "stargazers_count",
                     "forks_count", "open_issues_count", "pushed_at", "created_at")},
            "issues": issues, "pulls": pulls, "latest_release": release}

def _dt(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None

def analyze(snap, now=None):
    now = now or datetime.now(timezone.utc)
    issues = [i for i in snap.get("issues", []) if "pull_request" not in i]
    pulls = snap.get("pulls", [])
    ages = sorted((now - _dt(i["created_at"])).days for i in issues)
    stale = [i for i in issues if (now - _dt(i["updated_at"])).days >= 30]
    unlabeled = [i for i in issues if not i.get("labels")]
    bugs = [i for i in issues if any("bug" in l["name"].lower() for l in i.get("labels", []))]
    authors = Counter(i["user"]["login"] for i in issues + pulls if i.get("user"))
    merged = [p for p in pulls if p.get("merged_at")]
    merge_days = sorted((_dt(p["merged_at"]) - _dt(p["created_at"])).days for p in merged)
    rel = snap.get("latest_release") or {}
    rel_age = (now - _dt(rel["published_at"])).days if rel.get("published_at") else None
    pushed_age = (now - _dt(snap["meta"]["pushed_at"])).days if snap.get("meta", {}).get("pushed_at") else None

    def med(xs): return xs[len(xs)//2] if xs else None
    n = max(len(issues), 1)
    score = 100
    score -= min(30, 30 * len(stale) / n)                 # staleness
    score -= min(15, 15 * len(unlabeled) / n)             # triage coverage
    score -= min(15, 15 * len(bugs) / n)                  # bug load
    if med(ages) is not None: score -= min(15, med(ages) / 10)
    if pushed_age is not None: score -= min(15, pushed_age / 7)
    if rel_age is None: score -= 5
    elif rel_age > 180: score -= 10
    score = max(0, round(score))
    grade = "A" if score >= 85 else "B" if score >= 70 else "C" if score >= 55 else "D" if score >= 40 else "F"

    actions = []
    if stale: actions.append(f"Triage {len(stale)} stale issue(s) untouched 30+ days; oldest #{max(stale, key=lambda i: i['created_at'])['number'] if False else min(stale, key=lambda i: i['created_at'])['number']}")
    if unlabeled: actions.append(f"Label {len(unlabeled)} unlabeled issue(s) so contributors can pick work")
    if bugs: actions.append(f"Prioritize {len(bugs)} open bug(s) before new features")
    if pushed_age is not None and pushed_age > 30: actions.append(f"No push in {pushed_age} days; ship or post a status update")
    if rel_age is None: actions.append("Cut a first tagged release so users can pin a version")
    elif rel_age > 180: actions.append(f"Latest release is {rel_age} days old; cut a new release")
    if authors and len(authors) <= 2 and len(issues) + len(pulls) >= 10:
        actions.append("Bus-factor risk: activity concentrated in <=2 authors; recruit reviewers")
    if not actions: actions.append("Healthy: keep triage cadence and label discipline")

    return {"repo": snap.get("repo") or snap.get("meta", {}).get("full_name"),
            "pulse_score": score, "grade": grade,
            "open_issues": len(issues), "median_issue_age_days": med(ages),
            "stale_issues": len(stale), "unlabeled_issues": len(unlabeled),
            "open_bugs": len(bugs), "prs_sampled": len(pulls),
            "prs_merged": len(merged), "median_merge_days": med(merge_days),
            "distinct_authors": len(authors),
            "days_since_push": pushed_age, "days_since_release": rel_age,
            "stars": snap.get("meta", {}).get("stargazers_count"),
            "top_actions": actions[:5]}

def brief(p):
    lines = [f"REPO PULSE  {p['repo']}  score {p['pulse_score']}/100 ({p['grade']})",
             f"open issues {p['open_issues']} | median age {p['median_issue_age_days']}d | "
             f"stale {p['stale_issues']} | unlabeled {p['unlabeled_issues']} | bugs {p['open_bugs']}",
             f"PRs sampled {p['prs_sampled']} | merged {p['prs_merged']} | median merge {p['median_merge_days']}d | "
             f"authors {p['distinct_authors']} | stars {p['stars']}",
             f"days since push {p['days_since_push']} | days since release {p['days_since_release']}",
             "TOP ACTIONS:"]
    lines += [f"  {i}. {a}" for i, a in enumerate(p["top_actions"], 1)]
    return "\n".join(lines)

def run_agent(pulse):
    from openminion import Agent, ProviderError, TurnTimeoutError, tool
    recorded = {}
    @tool(min_scope="READ_ONLY", idempotent=True)
    def get_pulse() -> str:
        """Return the deterministic repo pulse table as JSON."""
        return json.dumps(pulse)
    @tool(min_scope="READ_ONLY", idempotent=True)
    def submit_brief(text: str) -> str:
        """Record the final action brief."""
        recorded["brief"] = text
        return "recorded"
    try:
        with Agent(instructions="Call get_pulse, then submit_brief with a 5-line "
                   "action brief using only numbers from the table. Never invent metrics.",
                   tools=[get_pulse, submit_brief],
                   forced_tools=["get_pulse"], session_id="repo-pulse") as agent:
            result = agent.run("Write the action brief for this repo.", timeout_seconds=90)
        return recorded.get("brief") or result.text
    except ProviderError as e:
        print(f"provider error: {e}", file=sys.stderr); return None
    except TurnTimeoutError as e:
        print(f"turn timeout: {e}", file=sys.stderr); return None

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo"); ap.add_argument("--snapshot")
    ap.add_argument("--agent", action="store_true"); ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.snapshot:
        snap = json.load(open(a.snapshot))
    elif a.repo:
        snap = fetch_snapshot(a.repo)
    else:
        ap.error("give --repo owner/name or --snapshot file")
    pulse = analyze(snap)
    print(json.dumps(pulse, indent=2) if a.json else brief(pulse))
    if a.agent:
        out = run_agent(pulse)
        if out: print("\nAGENT BRIEF:\n" + out)
        else: return 1
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
