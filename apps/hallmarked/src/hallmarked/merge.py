"""Pure logic: merge judged findings across workers, review/job verdicts, final review rendering."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import NamedTuple

from hallmarked.checks import normalize
from hallmarked.models import Finding, Review

UPHELD = frozenset({"upheld_by_judges", "upheld_by_human"})
# Job statuses reached only after the judging phase finished (budget_exceeded and blocked are not).
JUDGED_JOB_STATUSES = frozenset({"accepted", "rejected", "disputed"})
MIN_QUOTE_TOKENS = 2
MIN_QUOTE_CHARS = 12
_SEVERITY_RANK = {"critical": 3, "major": 2, "minor": 1, "nit": 0}
TOKEN_OVERLAP = 0.6


class MergedInput(NamedTuple):
    worker: str
    attempt: int
    index: int
    finding: Finding
    corrected_range: tuple[int, int]
    outcome: str


@dataclass(frozen=True)
class MergedFinding:
    file: str
    line_start: int
    line_end: int
    quote: str
    claim: str
    severity: str
    severity_reason: str
    found_by: list[str]
    claims: list[dict]  # [{"worker", "claim"}] for every merged finding, roster order


def _same_issue(a: MergedInput, b: MergedInput) -> bool:
    if a.finding.file != b.finding.file:
        return False
    (s1, e1), (s2, e2) = a.corrected_range, b.corrected_range
    if s1 > e2 or s2 > e1:
        return False
    qa, qb = normalize(a.finding.quote), normalize(b.finding.quote)
    if not qa or not qb:
        return False
    shorter = qa if len(qa) <= len(qb) else qb
    if len(shorter.split()) < MIN_QUOTE_TOKENS or len(shorter) < MIN_QUOTE_CHARS:
        return False  # a short quote matches too much by containment or token overlap
    if qa in qb or qb in qa:
        return True
    ta, tb = set(qa.split()), set(qb.split())
    return len(ta & tb) / min(len(ta), len(tb)) >= TOKEN_OVERLAP


def merge_findings(items: Sequence[MergedInput]) -> list[MergedFinding]:
    """Items must already be in roster order; groups, their first claim and their claims list
    follow that order. Merging is transitive within a file: if A~B and B~C then A, B and C form
    one group (union-find), but a group never holds two findings of the same worker: a worker's
    own findings are separate issues by its own account, so a union that would join two of them
    is skipped (pairs are tried in order, so the result is deterministic). The merged range is
    the union of the group's corrected ranges."""
    kept = [i for i in items if i.outcome in UPHELD]
    parent = list(range(len(kept)))
    workers = [{it.worker} for it in kept]  # valid at each root

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i in range(len(kept)):
        for j in range(i + 1, len(kept)):
            if _same_issue(kept[i], kept[j]):
                ri, rj = find(i), find(j)
                if ri != rj and not workers[ri] & workers[rj]:
                    lo, hi = min(ri, rj), max(ri, rj)
                    parent[hi] = lo
                    workers[lo] |= workers[hi]
    groups: dict[int, list[MergedInput]] = {}
    for i, it in enumerate(kept):
        groups.setdefault(find(i), []).append(it)
    out = []
    for root in sorted(groups):
        g = groups[root]
        first = g[0]
        top = max(g, key=lambda x: _SEVERITY_RANK[str(x.finding.severity)])
        out.append(MergedFinding(
            file=first.finding.file, line_start=min(x.corrected_range[0] for x in g),
            line_end=max(x.corrected_range[1] for x in g), quote=first.finding.quote,
            claim=first.finding.claim, severity=str(top.finding.severity),
            severity_reason=top.finding.severity_reason,
            found_by=sorted({x.worker for x in g}),
            claims=[{"worker": x.worker, "claim": x.finding.claim} for x in g]))
    return out


def review_accepted(review: Review, outcomes: Sequence[str | None],
                    other_reviews_have_upheld: bool, *, fabricated: int) -> bool:
    if fabricated:
        return False
    if review.no_issues_found:
        return not other_reviews_have_upheld
    return any(o in UPHELD for o in outcomes)


def job_status(*, blocked: bool, budget_exceeded: bool, any_disputed: bool,
               any_review_accepted: bool, final_review_written: bool) -> str:
    if blocked:
        return "blocked"
    if budget_exceeded:
        return "budget_exceeded"
    if any_disputed:
        return "disputed"
    if any_review_accepted and final_review_written:
        return "accepted"
    return "rejected"


def render_final_review(merged: Sequence[MergedFinding], job_meta: dict) -> tuple[dict, str]:
    """Pure and deterministic; JSON holds only dict/list/str/int/bool/None. Writers must
    serialise with sort_keys."""
    data = {
        "job": dict(job_meta),
        "findings": [{"file": m.file, "line_start": m.line_start, "line_end": m.line_end,
                      "severity": m.severity, "claim": m.claim, "quote": m.quote,
                      "severity_reason": m.severity_reason, "found_by": list(m.found_by),
                      "claims": [dict(c) for c in m.claims]}
                     for m in merged],
    }
    lines = ["# Final review", ""]
    for key in sorted(job_meta):
        lines.append(f"- {key}: {job_meta[key]}")
    lines += ["", f"{len(merged)} finding(s).", ""]
    for n, m in enumerate(merged, 1):
        lines += [f"## {n}. {m.file}:{m.line_start}-{m.line_end} [{m.severity}]", ""]
        lines += [f"- {c['worker']}: {c['claim']}" for c in m.claims]
        lines += ["", f"found by: {', '.join(m.found_by)}", ""]
    return data, "\n".join(lines)


def assemble_final(reviews: Sequence, judged: Sequence, meta: dict) -> tuple[dict, str, list[str]]:
    """Final review and accepted reviews from recorded reviews (ReviewRecord, roster order) and
    judged findings (JudgedFinding, after the human gate): (final_review data, markdown,
    accepted review names "<worker>.attempt<n>")."""
    outcome = {(jf.writer, jf.attempt, jf.index): jf.outcome for jf in judged}
    items: list[MergedInput] = []
    for rec in reviews:
        if rec.review is None:
            continue
        for fc in rec.check.findings:
            o = outcome.get((rec.worker, rec.attempt, fc.index))
            if o is None:
                continue
            f = rec.review.findings[fc.index]
            rng = ((fc.corrected_line_start, fc.corrected_line_end)
                   if fc.corrected_line_start is not None and fc.corrected_line_end is not None
                   else (f.line_start, f.line_end))
            items.append(MergedInput(rec.worker, rec.attempt, fc.index, f, rng, o))
    accepted: list[str] = []
    for rec in reviews:
        if rec.review is None or not rec.check.schema_valid:
            continue
        own = [outcome.get((rec.worker, rec.attempt, i)) for i in range(len(rec.review.findings))]
        others = any(o in UPHELD for (w, _, _), o in outcome.items() if w != rec.worker)
        if review_accepted(rec.review, own, others, fabricated=rec.check.fabricated):
            accepted.append(f"{rec.worker}.attempt{rec.attempt}")
    data, text = render_final_review(merge_findings(items), meta)
    return data, text, accepted
