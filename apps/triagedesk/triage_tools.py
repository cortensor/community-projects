"""Deterministic triage helpers exposed to the model as OpenMinion tools.

The model decides how to use these; the scoring itself is plain, testable
Python so a maintainer can audit every label the agent suggests.
"""
import json
import re

from openminion import tool

SEVERITY_SIGNALS = {
    "critical": ["data loss", "security", "vulnerability", "crash on startup",
                 "cannot login", "payment failed", "production down", "rce"],
    "high": ["crash", "broken", "regression", "timeout", "500 error",
             "does not work", "fails"],
    "medium": ["slow", "wrong", "missing", "inconsistent", "confusing"],
    "low": ["typo", "cosmetic", "minor", "nice to have"],
}
TYPE_SIGNALS = {
    "bug": ["bug", "crash", "error", "fails", "broken", "regression"],
    "feature": ["feature request", "please add", "would be nice", "support for"],
    "question": ["how do i", "how to", "question", "is it possible"],
    "docs": ["documentation", "docs", "readme", "typo"],
}
REPRO_CHECKS = {
    "version": r"\b\d+\.\d+(\.\d+)?\b",
    "steps_to_reproduce": r"(steps|reproduce|repro)",
    "expected_vs_actual": r"(expected|actual)",
    "logs_or_traceback": r"(traceback|log|stack)",
    "environment": r"(python|linux|windows|macos|ubuntu|docker)",
}

# Small built-in corpus so duplicate detection works offline in the demo.
KNOWN_ISSUES = [
    {"id": 101, "title": "Agent crashes on startup with config error"},
    {"id": 102, "title": "Slow response when session history is long"},
    {"id": 103, "title": "Add support for custom provider base URL"},
    {"id": 104, "title": "README install command uses wrong package name"},
    {"id": 105, "title": "Tool approval prompt does not show arguments"},
]


def _tokens(text):
    return set(re.findall(r"[a-z0-9]+", text.lower())) - {
        "the", "a", "an", "on", "in", "with", "for", "to", "of", "is"}


@tool(min_scope="READ_ONLY", idempotent=True)
def score_issue(title: str, body: str) -> str:
    """Score one GitHub issue: type, severity, labels, missing repro info."""
    text = f"{title}\n{body}".lower()
    severity = "low"
    for level in ("critical", "high", "medium", "low"):
        if any(s in text for s in SEVERITY_SIGNALS[level]):
            severity = level
            break
    issue_type = max(TYPE_SIGNALS,
                     key=lambda t: sum(s in text for s in TYPE_SIGNALS[t]))
    if sum(s in text for s in TYPE_SIGNALS[issue_type]) == 0:
        issue_type = "question"
    missing = [name for name, pat in REPRO_CHECKS.items()
               if not re.search(pat, text)]
    labels = [issue_type, f"severity:{severity}"]
    if missing and issue_type == "bug":
        labels.append("needs-repro")
    return json.dumps({
        "type": issue_type, "severity": severity, "labels": labels,
        "missing_info": missing,
        "ready_for_maintainer": not (issue_type == "bug" and len(missing) >= 3),
    })


@tool(min_scope="READ_ONLY", idempotent=True)
def find_similar(title: str) -> str:
    """Find likely duplicate issues by token overlap with the known corpus."""
    mine = _tokens(title)
    scored = []
    for issue in KNOWN_ISSUES:
        theirs = _tokens(issue["title"])
        overlap = len(mine & theirs) / max(len(mine | theirs), 1)
        if overlap >= 0.25:
            scored.append({"id": issue["id"], "title": issue["title"],
                           "similarity": round(overlap, 2)})
    scored.sort(key=lambda x: -x["similarity"])
    return json.dumps({"possible_duplicates": scored[:3]})
