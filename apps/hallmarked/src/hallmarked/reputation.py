"""Reputation from verified bundles: per model and per worker pass rates, fabricated share, judge
agreement, tokens and latency, with canary scores kept in their own section.

Only bundles that pass `verify_bundle` are read. Bundles that fail are listed as skipped with the
first failing stage. Canary jobs and offline (echo) jobs never feed the real-job numbers: that
rule lives in jobkind.counts_for_reputation and is not re-implemented here. Anything that cannot
be computed from the bundle (no calls logged, no reviews) is None, never 0.
"""
from __future__ import annotations

import json
import os
import statistics
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from hallmarked.canary_score import CANARY_KINDS
from hallmarked.jobkind import counts_for_reputation, has_echo_member, is_canary_job
from hallmarked.roster import WorkerSpec, normalise_model
from hallmarked.verify import CHECK_RE, verify_bundle

_BUNDLE_MARKERS = ("manifest.json", "ledger.jsonl", "job.json")


@dataclass(frozen=True)
class WorkerFacts:
    """What one roster member (reviewer or judge) did in one counted bundle."""
    worker: str
    model: str  # normalised with roster.normalise_model
    first_attempt_reviews: int = 0
    first_attempt_acceptable: int = 0
    findings: int = 0
    fabricated: int = 0
    judge_pairs: int = 0
    judge_agreed: int = 0
    tokens: int | None = None
    durations_ms: tuple[int, ...] = ()


@dataclass(frozen=True)
class CanaryFact:
    kind: str
    model: str
    worker: str
    passed: int
    total: int


@dataclass(frozen=True)
class BundleFacts:
    path: str  # relative to the scanned root, posix style
    counted: bool
    skip_reason: str | None = None  # "verify" | "canary" | "offline" | "blocked" | "unreadable" | a non-review kind (probe, post)
    stage: str | None = None  # first failing verify stage
    detail: str | None = None
    job_id: str | None = None
    rubric: str | None = None
    canary_kind: str | None = None
    canary: tuple[CanaryFact, ...] = ()
    workers: tuple[WorkerFacts, ...] = ()
    signature: str = "pinned"  # pinned | self_attested | unsigned


@dataclass
class Table:
    workers: list[dict] = field(default_factory=list)  # one row per (model, worker id)
    models: list[dict] = field(default_factory=list)  # one row per (model, rubric)
    canary: list[dict] = field(default_factory=list)  # one row per (model, worker id, kind)
    skipped: list[dict] = field(default_factory=list)
    counted: list[dict] = field(default_factory=list)  # {"path", "signature"}
    scanned: int = 0
    self_attested: "Table | None" = None  # bundles not checked against a pinned key, kept apart

    def to_dict(self) -> dict:
        out = {"bundles": {"scanned": self.scanned, "counted": self.counted, "skipped": self.skipped},
               "leaderboard": leaderboard(self), "models": self.models, "workers": self.workers,
               "canary": self.canary}
        if self.self_attested is not None:
            sa = self.self_attested
            out["self_attested"] = {"leaderboard": leaderboard(sa), "models": sa.models,
                                    "workers": sa.workers, "canary": sa.canary}
        return out


# -- pure helpers ------------------------------------------------------------------------------

def _int(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _rate(num: int, den: int) -> float | None:
    return None if den == 0 else num / den


def judge_agreement(judged_findings: list[dict]) -> dict[str, tuple[int, int]]:
    """Per judge id: (first-round pairs, pairs where the two judges agreed without a second opinion).
    Agreement means equal votes that are not unsure; a failed vote (None) is never agreement."""
    out: dict[str, list[int]] = {}
    for f in judged_findings:
        judges, votes = f.get("judges"), f.get("votes")
        if not (isinstance(judges, list) and isinstance(votes, list) and len(judges) == 2 == len(votes)):
            continue
        if not all(isinstance(j, str) for j in judges):
            continue
        agreed = (f.get("second_opinion") is None and votes[0] is not None
                  and votes[0] == votes[1] and votes[0] != "unsure")
        for j in judges:
            counts = out.setdefault(j, [0, 0])
            counts[0] += 1
            counts[1] += int(agreed)
    return {j: (c[0], c[1]) for j, c in out.items()}


def log_usage(log: Any) -> tuple[int | None, tuple[int, ...]]:
    """(total tokens or None, call durations in ms) from a findings/<id>.json document. Only the
    agent run calls count; a line without usable data adds nothing."""
    tokens: int | None = None
    durations: list[int] = []
    lines = log.get("lines") if isinstance(log, dict) else None
    for line in lines if isinstance(lines, list) else []:
        if not (isinstance(line, dict) and line.get("block") == "agent" and line.get("operation") == "run"):
            continue
        d = _int(line.get("duration_ms"))
        if d is not None:
            durations.append(d)
        stats = line.get("tokens")
        if isinstance(stats, dict):
            parts = [_int(stats.get("input_tokens")), _int(stats.get("output_tokens"))]
            if any(p is not None for p in parts):
                tokens = (tokens or 0) + sum(p for p in parts if p is not None)
    return tokens, tuple(durations)


# -- reading bundles ---------------------------------------------------------------------------

def _read(root: Path, rel: str) -> Any:
    return json.loads((root / rel).read_text(encoding="utf-8"))


def _rubric_key(job: dict) -> str:
    rubric = job.get("rubric")
    if isinstance(rubric, dict) and isinstance(rubric.get("name"), str):
        return f"{rubric['name']}@{rubric.get('version')}"
    return "unknown"


def _roster_models(job: dict) -> tuple[dict[str, str], set[str]]:
    """(id -> normalised model for workers and judges, ids of the reviewers)."""
    roster = job["roster"]
    models = {m["id"]: normalise_model(m["model"]) for m in [*roster["workers"], *roster["judges"]]}
    return models, {m["id"] for m in roster["workers"]}


def _canary_facts(root: Path, job: dict, models: dict[str, str]) -> tuple[CanaryFact, ...]:
    scores = _read(root, "canary.json")
    kind = scores["kind"]
    if kind not in CANARY_KINDS:
        raise ValueError(f"unknown canary kind {kind!r}")
    facts = []
    if kind == "worker":
        planted = _int(scores["planted"]) or 0
        for w, s in scores["workers"].items():
            facts.append(CanaryFact(kind, models[w], w, _int(s["planted_found"]) or 0, planted))
    elif kind == "clean":
        for w, s in scores["workers"].items():
            facts.append(CanaryFact(kind, models[w], w, int(s["passed"] is True), 1))
    else:
        for j, s in scores["judges"].items():
            facts.append(CanaryFact(kind, models[j], j, _int(s["rejected"]) or 0, _int(s["calls"]) or 0))
    return tuple(facts)


def _worker_facts(root: Path, job: dict) -> tuple[WorkerFacts, ...]:
    models, reviewers = _roster_models(job)
    judged = _read(root, "judging.json").get("findings") if (root / "judging.json").is_file() else []
    agreement = judge_agreement([f for f in judged if isinstance(f, dict)] if isinstance(judged, list) else [])
    first = {w: [0, 0] for w in reviewers}  # reviews, acceptable
    findings = {w: [0, 0] for w in reviewers}  # all findings, fabricated
    for path in sorted(root.glob("checks/*.json")):
        m = CHECK_RE.fullmatch(path.relative_to(root).as_posix())
        if m is None or m[1] not in reviewers:
            continue
        check = _read(root, path.relative_to(root).as_posix())
        if int(m[2]) == 1:  # reputation counts first attempts only
            # a triage check's fabricated count also covers its labels and duplicates (none in code review)
            findings[m[1]][0] += sum(len(check.get(k) or []) for k in ("findings", "labels", "duplicates"))
            findings[m[1]][1] += _int(check.get("fabricated")) or 0
            first[m[1]][0] += 1
            first[m[1]][1] += int(check.get("mechanically_acceptable") is True)
    out = []
    for wid in sorted(models):
        log = root / f"findings/{wid}.json"
        tokens, durations = log_usage(_read(root, f"findings/{wid}.json")) if log.is_file() else (None, ())
        pairs, agreed = agreement.get(wid, (0, 0))
        out.append(WorkerFacts(
            worker=wid, model=models[wid], first_attempt_reviews=first.get(wid, (0, 0))[0],
            first_attempt_acceptable=first.get(wid, (0, 0))[1], findings=findings.get(wid, (0, 0))[0],
            fabricated=findings.get(wid, (0, 0))[1], judge_pairs=pairs, judge_agreed=agreed,
            tokens=tokens, durations_ms=durations))
    return tuple(out)


def _find_bundles(root: Path) -> list[Path]:
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        if any(name in filenames for name in _BUNDLE_MARKERS):
            found.append(Path(dirpath))
            dirnames[:] = []
        else:
            dirnames.sort()
    return sorted(found, key=lambda p: p.relative_to(root).as_posix())


_NON_REVIEW_KINDS = {"probe": "probe bundle, not a review job", "post": "post record, not a review job"}


def _scan_one(root: Path, path: Path, public_raw: bytes | None) -> BundleFacts:
    rel = path.relative_to(root).as_posix() or "."
    report = verify_bundle(path, public_raw, allow_unpinned=public_raw is None)
    sig = report.signature
    if not report.ok:
        first = report.failures[0]
        return BundleFacts(rel, False, "verify", first.stage, f"{first.record}: {' '.join(first.detail.split())}",
                           signature=sig)
    try:
        job = _read(path, "job.json")
        if isinstance(job, dict) and job.get("kind") in _NON_REVIEW_KINDS:  # no roster, no review of its own
            return BundleFacts(rel, False, _NON_REVIEW_KINDS[job["kind"]], None, None, signature=sig)
        models, _ = _roster_models(job)
        base = dict(path=rel, signature=sig, job_id=job.get("id") if isinstance(job.get("id"), str) else None,
                    rubric=_rubric_key(job))
        if job.get("offline") is True or has_echo_member(job):  # before canary: echo jobs never feed any row
            return BundleFacts(counted=False, skip_reason="offline", canary_kind=None, **base)
        if is_canary_job(job):
            return BundleFacts(counted=False, skip_reason="canary", canary_kind=job["canary"],
                               canary=_canary_facts(path, job, models), **base)
        status = _read(path, "result.json").get("status")
        if not counts_for_reputation(job, status):  # the shared rule stays authoritative
            return BundleFacts(counted=False, skip_reason="blocked" if status == "blocked" else "offline", **base)
        return BundleFacts(counted=True, workers=_worker_facts(path, job), **base)
    except Exception as e:  # a verified bundle that still cannot be read is listed, never counted
        return BundleFacts(rel, False, "unreadable", "read", f"{type(e).__name__}: {e}", signature=sig)


def scan_bundles(root: Path, public_raw: bytes | None, allow_self_attested: bool = False) -> list[BundleFacts]:
    """Verify and read every bundle under `root` (or `root` itself). Fails closed: without a pinned
    key it raises ValueError unless `allow_self_attested`, which accepts a bundle's own embedded
    signature; such bundles carry signature "self_attested" (or "unsigned") and `reputation` keeps
    them out of the main rows."""
    if public_raw is None and not allow_self_attested:
        raise ValueError("a pinned public key is required (or allow_self_attested)")
    root = Path(root)
    if not root.is_dir():
        raise NotADirectoryError(str(root))
    return [_scan_one(root, p, public_raw) for p in _find_bundles(root)]


# -- the table ---------------------------------------------------------------------------------

def _acc() -> dict:
    return {"jobs": 0, "reviews": 0, "acceptable": 0, "findings": 0, "fabricated": 0, "pairs": 0,
            "agreed": 0, "tokens": None, "durations": []}


def _add(acc: dict, w: WorkerFacts) -> None:
    acc["jobs"] += 1
    acc["reviews"] += w.first_attempt_reviews
    acc["acceptable"] += w.first_attempt_acceptable
    acc["findings"] += w.findings
    acc["fabricated"] += w.fabricated
    acc["pairs"] += w.judge_pairs
    acc["agreed"] += w.judge_agreed
    if w.tokens is not None:
        acc["tokens"] = (acc["tokens"] or 0) + w.tokens
    acc["durations"].extend(w.durations_ms)


def _row(acc: dict) -> dict:
    d = acc["durations"]
    return {"jobs": acc["jobs"],
            "first_attempt_reviews": acc["reviews"], "first_attempt_pass_rate": _rate(acc["acceptable"], acc["reviews"]),
            "findings": acc["findings"], "fabricated": acc["fabricated"],
            "fabricated_share": _rate(acc["fabricated"], acc["findings"]),
            "judge_pairs": acc["pairs"], "judge_agreement_rate": _rate(acc["agreed"], acc["pairs"]),
            "tokens": acc["tokens"], "model_calls": len(d),
            "latency_ms_median": statistics.median(d) if d else None}


def _canary_rows(facts: list[BundleFacts]) -> tuple[list[dict], dict[str, dict[str, list[int]]]]:
    per_worker: dict[tuple[str, str, str], list[int]] = {}
    per_model: dict[str, dict[str, list[int]]] = {}
    for b in facts:
        for c in b.canary:
            acc = per_worker.setdefault((c.model, c.worker, c.kind), [0, 0, 0])
            acc[0] += 1
            acc[1] += c.passed
            acc[2] += c.total
            mk = per_model.setdefault(c.model, {}).setdefault(c.kind, [0, 0])
            mk[0] += c.passed
            mk[1] += c.total
    rows = [{"model": m, "worker": w, "kind": k, "bundles": a[0], "passed": a[1], "total": a[2],
             "pass_rate": _rate(a[1], a[2])} for (m, w, k), a in sorted(per_worker.items())]
    return rows, per_model


def reputation(facts: list[BundleFacts]) -> Table:
    """Aggregate pinned-signature bundles into the worker and model rows; bundles that were not
    checked against a pinned key go to `Table.self_attested`, never the main rows. Canary bundles
    only feed the canary rows and the models' canary pass rates."""
    pinned = [b for b in facts if b.signature == "pinned"]
    table = _aggregate(pinned)
    table.scanned = len(facts)
    table.counted = [{"path": b.path, "signature": b.signature} for b in facts if b.counted]
    table.skipped = [{"path": b.path, "reason": b.skip_reason, "stage": b.stage, "detail": b.detail,
                      "signature": b.signature} for b in facts if not b.counted]
    rest = [b for b in facts if b.signature != "pinned"]
    if rest:
        table.self_attested = _aggregate(rest)
    return table


def _aggregate(facts: list[BundleFacts]) -> Table:
    by_worker: dict[tuple[str, str], dict] = {}
    by_model: dict[tuple[str, str], dict] = {}
    for b in facts:
        if not b.counted:
            continue
        for w in b.workers:
            _add(by_worker.setdefault((w.model, w.worker), _acc()), w)
            _add(by_model.setdefault((w.model, b.rubric or "unknown"), _acc()), w)
    canary, canary_by_model = _canary_rows(facts)
    models = []
    for (model, rubric), acc in sorted(by_model.items()):
        c = canary_by_model.get(model, {})
        models.append({"model": model, "rubric": rubric, **_row(acc),
                       "canary_pass_rate": {k: _rate(*c[k]) if k in c else None for k in CANARY_KINDS}})
    return Table(workers=[{"model": m, "worker": w, **_row(acc)} for (m, w), acc in sorted(by_worker.items())],
                 models=models, canary=canary)


def leaderboard(table: Table) -> list[dict]:
    """Reviewers with at least one first-attempt review, best pass rate first, then fewer
    fabricated findings, then more reviews, then model and id."""
    rows = [r for r in table.workers if r["first_attempt_reviews"] > 0]
    rows.sort(key=lambda r: (-r["first_attempt_pass_rate"], r["fabricated_share"] or 0.0,
                             -r["first_attempt_reviews"], r["model"], r["worker"]))
    return [{"rank": i, "model": r["model"], "worker": r["worker"],
             "first_attempt_pass_rate": r["first_attempt_pass_rate"],
             "fabricated_share": r["fabricated_share"], "reviews": r["first_attempt_reviews"]}
            for i, r in enumerate(rows, 1)]


# -- worker selection --------------------------------------------------------------------------

def select_workers(candidates: list[WorkerSpec], table: Table, n: int) -> list[WorkerSpec]:
    """Pick `n` workers: one slot goes to the least-tested candidate (fewest first-attempt reviews;
    no history counts as zero; ties by roster order), the rest to the highest first-attempt pass
    rate (candidates without history after those with it; ties by roster order). With n at least
    the number of candidates, all are returned in roster order. Otherwise the result lists the
    pass-rate picks first, then the exploration pick.

    Known limits (recorded departures): history is keyed by (model, worker id) over all rubrics, not
    per rubric yet; and with n == 1 the single slot is the exploration slot, so the best-rated
    candidate is never chosen alone."""
    if n < 1:
        raise ValueError("n must be at least 1")
    if n >= len(candidates):
        return list(candidates)
    rows = {(r["model"], r["worker"]): r for r in table.workers}

    def history(c: WorkerSpec) -> tuple[int, float | None]:
        r = rows.get((normalise_model(c.model), c.id))
        return (r["first_attempt_reviews"], r["first_attempt_pass_rate"]) if r else (0, None)

    order = list(range(len(candidates)))
    explorer = min(order, key=lambda i: (history(candidates[i])[0], i))
    rest = [i for i in order if i != explorer]
    rest.sort(key=lambda i: (history(candidates[i])[1] is None, -(history(candidates[i])[1] or 0.0), i))
    return [candidates[i] for i in rest[:n - 1]] + [candidates[explorer]]


# -- text output -------------------------------------------------------------------------------

def _fmt(value: Any, pct: bool = False) -> str:
    if value is None:
        return "-"
    if pct:
        return f"{value * 100:.1f}%"
    return f"{value:g}" if isinstance(value, float) else str(value)


def format_report(table: Table) -> list[str]:
    lines = [f"bundles: {table.scanned} scanned, {len(table.counted)} counted, "
             f"{len(table.skipped)} skipped"]
    lines += _format_rows(table, "")
    if table.self_attested is not None:
        lines += ["", "self-attested (signature not checked against a pinned key; kept out of the rows above)"]
        lines += _format_rows(table.self_attested, "  ")
    if table.counted or table.skipped:
        lines += ["", "bundle signatures"]
        lines += [f"  {c['path']}  counted  signature={c['signature']}" for c in table.counted]
        lines += [f"  {s['path']}  skipped  signature={s['signature']}" for s in table.skipped]
    if table.skipped:
        lines += ["", "skipped bundles"]
        for s in table.skipped:
            why = s["reason"] if s["stage"] is None else f"{s['reason']} at stage {s['stage']}"
            lines.append(f"  {s['path']}  {why}" + (f"  ({s['detail']})" if s["reason"] in ("verify", "unreadable") else ""))
    return lines


def _format_rows(table: Table, ind: str) -> list[str]:
    lines = ["", ind + "leaderboard (first-attempt mechanical pass rate)"]
    board = leaderboard(table)
    if not board:
        lines.append("  no counted reviews")
    for e in board:
        lines.append(f"  {e['rank']:>2}. {e['model']} / {e['worker']}  pass {_fmt(e['first_attempt_pass_rate'], True)}"
                     f"  fabricated {_fmt(e['fabricated_share'], True)}  reviews {e['reviews']}")
    lines += ["", "per-model reliability (real jobs; canary pass rates are separate)"]
    if not table.models:
        lines.append("  none")
    for r in table.models:
        c = r["canary_pass_rate"]
        lines.append(f"  {r['model']} [{r['rubric']}]  pass {_fmt(r['first_attempt_pass_rate'], True)}"
                     f"  fabricated {_fmt(r['fabricated_share'], True)}"
                     f"  judge agreement {_fmt(r['judge_agreement_rate'], True)}"
                     f"  tokens {_fmt(r['tokens'])}  latency median {_fmt(r['latency_ms_median'])} ms"
                     f"  canary worker {_fmt(c['worker'], True)} clean {_fmt(c['clean'], True)}"
                     f" judge {_fmt(c['judge'], True)}")
    lines += ["", "canary results (kept apart from real jobs)"]
    if not table.canary:
        lines.append("  none")
    for r in table.canary:
        lines.append(f"  {r['kind']}: {r['model']} / {r['worker']}  {r['passed']}/{r['total']}"
                     f"  rate {_fmt(r['pass_rate'], True)}  bundles {r['bundles']}")
    return lines
