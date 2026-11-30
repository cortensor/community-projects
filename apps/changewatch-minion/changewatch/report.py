"""Markdown rendering for ChangeWatch reports.

Rendering is deterministic: the same report model and run header always
produce the same document, byte for byte.
"""

from __future__ import annotations

import json

from .models import ChangeFacts, ChangeWatchReport, FileClusterReview


def deterministic_delta(
    previous_profile: str,
    reviews: list[FileClusterReview],
    facts: ChangeFacts,
) -> str:
    """Delta between this run and the previous run's stored profile.

    Computed from stored structured state + deterministic git facts —
    never model-written. The composer produced a wrong delta 2 times in
    3 runs (run 2b: "No changes in the `total` function implementation
    details" contradicting its own change set; run 2c: "No new risk
    areas have been identified." saying nothing about the change), so
    the delta is derived here from data the pipeline already trusts.
    (FINDINGS.md F10.)
    """
    if not previous_profile:
        return ""
    try:
        prev = json.loads(previous_profile)
    except ValueError:
        return ""
    prev_range = prev.get("range", "the previous run")
    prev_risk = {
        c["cluster"]: c.get("risk_level", "low")
        for c in prev.get("clusters", [])
    }
    subjects = "; ".join(c.subject for c in facts.commits) or "no commits"
    parts = [
        f"Since {prev_range}: {subjects} "
        f"({len(facts.commits)} commit(s), {len(facts.files)} file(s), "
        f"+{facts.total_additions}/-{facts.total_deletions})."
    ]
    moves: list[str] = []
    for review in reviews:
        old = prev_risk.get(review.cluster)
        if old is None:
            moves.append(f"{review.cluster} is a new cluster ({review.risk_level})")
        elif old != review.risk_level:
            moves.append(f"{review.cluster} risk {old} -> {review.risk_level}")
        else:
            moves.append(f"{review.cluster} risk unchanged ({review.risk_level})")
    for name in prev_risk:
        if name not in {r.cluster for r in reviews}:
            moves.append(f"{name} no longer changed")
    if moves:
        parts.append("; ".join(moves) + ".")
    return " ".join(parts)


def select_previous_profile(
    candidates: list[tuple[str, float, str]], current_range: str
) -> str:
    """Pick the previous run's profile from (range, mtime, content) triples.

    Profiles are stored one file per range, so re-running the same range
    must not make the run its own "previous run" (run 2d read run 2c's
    v2..v3 profile as its previous run and wrote the delta "Since
    v2..v3" for a v2..v3 report). The newest profile whose range
    differs from the current range wins; "" when there is none.
    """
    best: tuple[float, str] | None = None
    for range_spec, mtime, content in candidates:
        if range_spec == current_range:
            continue
        if best is None or mtime > best[0]:
            best = (mtime, content)
    return best[1] if best else ""


def headline_is_echo(headline: str, previous_profile: str) -> bool:
    """True when the headline repeats the previous run's headline or any
    of its cluster summaries verbatim — the composer echoing stored
    text instead of summarising this run (run 2b's headline was the
    run-1 src review, word for word)."""
    if not headline or not previous_profile:
        return False
    try:
        prev = json.loads(previous_profile)
    except ValueError:
        return False
    norm = headline.strip().lower()
    candidates = [prev.get("headline", "")]
    candidates += [c.get("summary", "") for c in prev.get("clusters", [])]
    return any(norm and norm == str(c).strip().lower() for c in candidates)


def render_report(
    report: ChangeWatchReport,
    facts: ChangeFacts,
    header_lines: list[str],
    review_failures: list[str],
) -> str:
    lines: list[str] = []
    lines.append(f"# ChangeWatch — {report.repo_name} `{report.range}`")
    lines.append("")
    lines.append("## Run header")
    lines.append("")
    for line in header_lines:
        lines.append(f"- {line}")
    lines.append("")
    lines.append(f"**Headline:** {report.headline}")
    lines.append("")
    lines.append(f"**Overall risk:** {report.overall_risk}")
    lines.append("")
    if report.delta_since_last_run:
        lines.append("## What changed since last time")
        lines.append("")
        lines.append(report.delta_since_last_run)
        lines.append("")
    lines.append("## Change set")
    lines.append("")
    lines.append(
        f"{len(facts.commits)} commit(s), {len(facts.files)} file(s), "
        f"+{facts.total_additions} / -{facts.total_deletions} lines."
    )
    lines.append("")
    for c in facts.commits:
        lines.append(f"- `{c.sha}` {c.subject} ({c.author})")
    lines.append("")
    lines.append("## Cluster reviews")
    for review in report.cluster_reviews:
        lines.append("")
        lines.append(f"### {review.cluster} — risk: {review.risk_level}")
        lines.append("")
        lines.append(review.summary)
        if review.behavior_changes:
            lines.append("")
            lines.append("Behavior changes:")
            for item in review.behavior_changes:
                lines.append(f"- {item}")
        if review.tests_touched:
            lines.append("")
            lines.append(f"Tests touched: {', '.join(review.tests_touched)}")
        if review.tests_missing:
            lines.append("")
            lines.append("Tests possibly missing:")
            for item in review.tests_missing:
                lines.append(f"- {item}")
        if review.notable_files:
            lines.append("")
            lines.append(f"Notable files: {', '.join(review.notable_files)}")
    if review_failures:
        lines.append("")
        lines.append("## Review failures (reported, never dropped silently)")
        lines.append("")
        for failure in review_failures:
            lines.append(f"- {failure}")
    if report.recommendations:
        lines.append("")
        lines.append("## Recommendations")
        lines.append("")
        for rec in report.recommendations:
            lines.append(f"- {rec}")
    lines.append("")
    return "\n".join(lines)
