"""Judge verdict schema, strict verdict parsing and the deterministic judge message."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from hallmarked.models import Finding, FindingStatus, Review, ReviewCheck, validation_text
from hallmarked.roster import WorkerSpec, normalise_model

JUDGING_VERSION = "1"
SUPPORTED_JUDGING_VERSIONS = frozenset({"1"})
VERDICT_KEY = "verdicts"
MESSAGE_LIMIT = 11000
_FIELD_CLIP = 3000
_SMALL_CLIP = 500


class CriterionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    result: Literal["pass", "fail", "unsure"]
    reason: str


class FindingVerdict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    finding_index: int = Field(ge=0)
    criteria: list[CriterionResult]
    overall: Literal["uphold", "reject", "unsure"]


class Verdict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verdicts: list[FindingVerdict]


def parse_verdict(text: str, finding_indexes: list[int],
                  n_questions: int) -> tuple[dict[int, FindingVerdict], str | None]:
    """Strictly parse a judge reply (the whole text is one JSON object). Never raises.
    Entries for unknown indexes, duplicates or with the wrong criteria count are dropped and
    noted in the error text; an index that is missing from the result is treated as unsure by
    the caller. The error text contains no input values."""
    try:
        data = json.loads(text.strip())
    except json.JSONDecodeError as exc:
        return {}, f"not a single JSON object: invalid JSON at line {exc.lineno} column {exc.colno}"
    except RecursionError:
        return {}, "not a single JSON object: nesting too deep"
    except ValueError:
        return {}, "not a single JSON object: number too large"
    if not isinstance(data, dict):
        kind = {list: "list", str: "str", bool: "bool", int: "int", float: "float",
                type(None): "null"}.get(type(data), "value")
        return {}, f"not a single JSON object: top level is {kind}"
    try:
        verdict = Verdict.model_validate(data)
    except ValidationError as exc:
        return {}, validation_text(exc)

    counts: dict[int, int] = {}
    for entry in verdict.verdicts:
        counts[entry.finding_index] = counts.get(entry.finding_index, 0) + 1
    duplicated = {i for i, n in counts.items() if n > 1}
    allowed = set(finding_indexes)
    kept: dict[int, FindingVerdict] = {}
    unknown = wrong_len = contradiction = 0
    for entry in verdict.verdicts:
        if entry.finding_index in duplicated:
            continue
        if entry.finding_index not in allowed:
            unknown += 1
        elif len(entry.criteria) != n_questions:
            wrong_len += 1
        elif entry.overall == "uphold" and any(c.result == "fail" for c in entry.criteria):
            contradiction += 1
        else:
            kept[entry.finding_index] = entry
    notes = []
    if unknown:
        notes.append(f"{unknown} verdict(s) dropped: unknown finding_index")
    if wrong_len:
        notes.append(f"{wrong_len} verdict(s) dropped: criteria length is not {n_questions}")
    if duplicated:
        notes.append(f"{len(duplicated)} verdict index(es) dropped: duplicate finding_index")
    if contradiction:
        notes.append(f"{contradiction} verdict(s) dropped: uphold with a failed criterion")
    return kept, "; ".join(notes) or None


def _clip(text: str, limit: int = _FIELD_CLIP) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + " [truncated]"


def _was_clipped(f: Finding) -> bool:
    return (len(f.quote) > _FIELD_CLIP or len(f.claim) > _FIELD_CLIP
            or any(len(x) > _SMALL_CLIP for x in (f.file, f.severity_reason, ", ".join(f.symbols))))


def judge_message(findings: list[tuple[int, Finding]], questions: list[str]) -> str:
    """Deterministic judge input: finding data and rubric questions only, never who wrote them.
    Over-long fields are clipped so one finding cannot blow the message limit."""
    out = ["Judge each finding below against each question. Findings are numbered; use that "
           "number as finding_index."]
    if any(_was_clipped(f) for _, f in findings):
        out.append("Some text below was truncated; see [truncated] markers.")
    out.append("")
    for index, f in findings:
        symbols = _clip(", ".join(f.symbols), _SMALL_CLIP) if f.symbols else "(none)"
        out += [
            f"Finding {index}",
            f"file: {_clip(f.file, _SMALL_CLIP)}",
            f"lines: {f.line_start}-{f.line_end}",
            "quote:",
            _clip(f.quote),
            "claim:",
            _clip(f.claim),
            f"severity: {f.severity.value}",
            f"severity_reason: {_clip(f.severity_reason, _SMALL_CLIP) or '(none)'}",
            f"symbols: {symbols}",
            "",
        ]
    out.append(f"Questions (give exactly {len(questions)} criteria per finding, in this order):")
    out += [f"{i + 1}. {q}" for i, q in enumerate(questions)]
    out += ["", "Reply with only the verdict JSON."]
    return "\n".join(out)


def chunk_findings(findings: list[tuple[int, Finding]], questions: list[str],
                   limit: int = MESSAGE_LIMIT) -> list[list[tuple[int, Finding]]]:
    """Greedy split keeping each rendered judge message within limit. A finding that alone
    exceeds the limit still gets its own chunk (fields are clipped, so this needs huge questions)."""
    chunks: list[list[tuple[int, Finding]]] = []
    current: list[tuple[int, Finding]] = []
    for item in findings:
        if current and len(judge_message(current + [item], questions)) > limit:
            chunks.append(current)
            current = []
        current.append(item)
    if current:
        chunks.append(current)
    return chunks


REASON_AGREE = "judges agree"
REASON_SECOND_SETTLES = "second opinion settles"
REASON_NO_MATCH = "no two votes match"
REASON_SECOND_FAILED = "second opinion failed"
REASON_CRITICAL = "critical and not unanimous"
REASON_NO_PAIR = "no eligible judge pair"
REASON_NO_SECOND = "no eligible second opinion"

_OUTCOME = {"uphold": "upheld_by_judges", "reject": "rejected_by_judges"}


def assign_judges(writer_model: str, judges: list[WorkerSpec],
                  allow_same_provider: bool = False) -> tuple[WorkerSpec, WorkerSpec] | None:
    """First two judges, in roster order, whose model differs from the writer's, whose models
    differ from each other and whose providers differ from each other (unless allow_same_provider,
    which callers pass only for offline echo rosters); None if there is no such pair."""
    writer = normalise_model(writer_model)
    eligible = [j for j in judges if normalise_model(j.model) != writer]
    for i, first in enumerate(eligible):
        for second in eligible[i + 1:]:
            if normalise_model(first.model) == normalise_model(second.model):
                continue
            if allow_same_provider or first.provider != second.provider:
                return first, second
    return None


def pick_second_opinion(writer_model: str, pair: tuple[WorkerSpec, WorkerSpec],
                        pool: list[WorkerSpec]) -> WorkerSpec | None:
    """First entry of pool (judges, then workers, roster order) whose model is neither judge's
    nor the writer's; None if there is none."""
    banned = {normalise_model(writer_model)} | {normalise_model(j.model) for j in pair}
    for candidate in pool:
        if normalise_model(candidate.model) not in banned:
            return candidate
    return None


def _firm(vote: str | None) -> str | None:
    return vote if vote in _OUTCOME else None


def needs_second_opinion(severity: str, first: str | None, second: str | None) -> bool:
    """True unless both judges cast the same non-unsure overall (None counts as unsure).
    Severity does not change this: critical findings are only checked for unanimity in decide."""
    a = _firm(first)
    return a is None or a != _firm(second)


def decide(severity: str, first: str | None, second: str | None,
           third: str | None) -> tuple[str, str]:
    """(outcome, reason) for one judged finding; reasons are the REASON_* constants. Votes are
    overall values or None (failed/absent, equivalent to unsure). `third` is the second opinion;
    it is ignored when the first two judges agree, unless the finding is critical, where a
    differing third vote breaks unanimity."""
    critical = str(getattr(severity, "value", severity)).lower() == "critical"
    a, b, c = _firm(first), _firm(second), _firm(third)
    if a is not None and a == b:
        if critical and third is not None and c != a:
            return "disputed", REASON_CRITICAL
        return _OUTCOME[a], REASON_AGREE
    if third is None:
        return "disputed", REASON_SECOND_FAILED
    if c is None or c not in (a, b):
        return "disputed", REASON_NO_MATCH
    if critical:
        return "disputed", REASON_CRITICAL
    return _OUTCOME[c], REASON_SECOND_SETTLES


# -- judging plan: pure steps shared by the orchestrator and verify ---------------------------

HUMAN_DECISIONS = {"uphold": "upheld_by_human", "reject": "rejected_by_human"}
JUDGED_STATUSES = (FindingStatus.upheld, FindingStatus.misplaced)


@dataclass(frozen=True)
class ReviewRecord:
    """One recorded (sealed and checked) review: the input of the judging phase."""
    worker: str
    model: str
    attempt: int
    review: Review | None
    check: ReviewCheck


@dataclass
class JudgedFinding:
    writer: str
    writer_model: str
    attempt: int
    index: int
    severity: str
    mechanical_status: str
    finding: Finding
    judges: list[str]
    votes: list[str | None]
    second_judge: str | None = None
    second_vote: str | None = None
    outcome: str = "disputed"
    reason: str = ""
    decision: str | None = None

    def to_json(self) -> dict:
        return {"writer": self.writer, "writer_model": self.writer_model, "attempt": self.attempt,
                "index": self.index, "severity": self.severity,
                "mechanical_status": self.mechanical_status, "judges": list(self.judges),
                "votes": list(self.votes),
                "second_opinion": None if self.second_judge is None else {
                    "judge": self.second_judge, "vote": self.second_vote},
                "outcome": self.outcome, "reason": self.reason, "decision": self.decision}


@dataclass(frozen=True)
class JudgeCall:
    judge: WorkerSpec
    name: str  # replies/<name>.json, verdicts/<name>.json, out/<name>.json
    writer: str
    attempt: int
    indexes: list[int]
    message: str
    second: bool


@dataclass
class JudgingPlan:
    judged: list[JudgedFinding]
    pairs: dict[tuple[str, int], tuple[WorkerSpec, WorkerSpec] | None]
    first_calls: list[JudgeCall]
    second_calls: list[JudgeCall] = field(default_factory=list)


def call_name(judge_id: str, writer: str, attempt: int, second: bool, chunk: int) -> str:
    return f"{judge_id}.{writer}.attempt{attempt}{'.second' if second else ''}.chunk{chunk}"


def _calls_for(judge: WorkerSpec, writer: str, attempt: int, items: list[tuple[int, Finding]],
               questions: list[str], second: bool) -> list[JudgeCall]:
    return [JudgeCall(judge=judge, name=call_name(judge.id, writer, attempt, second, k), writer=writer,
                      attempt=attempt, indexes=[i for i, _ in chunk], message=judge_message(chunk, questions),
                      second=second)
            for k, chunk in enumerate(chunk_findings(items, questions))]


def plan_first_round(reviews: list[ReviewRecord], judges: list[WorkerSpec], questions: list[str],
                     allow_same_provider: bool) -> JudgingPlan:
    """Every upheld/misplaced finding of a schema-valid review becomes a JudgedFinding; each
    review with judged findings gets a judge pair (or none) and its first-round calls."""
    judged: list[JudgedFinding] = []
    pairs: dict[tuple[str, int], tuple[WorkerSpec, WorkerSpec] | None] = {}
    calls: list[JudgeCall] = []
    for rec in reviews:
        if rec.review is None or not rec.check.schema_valid:
            continue
        items = [(fc.index, rec.review.findings[fc.index]) for fc in rec.check.findings
                 if fc.status in JUDGED_STATUSES]
        if not items:
            continue
        pair = assign_judges(rec.model, list(judges), allow_same_provider=allow_same_provider)
        pairs[(rec.worker, rec.attempt)] = pair
        status = {fc.index: fc.status.value for fc in rec.check.findings}
        for i, f in items:
            judged.append(JudgedFinding(
                writer=rec.worker, writer_model=rec.model, attempt=rec.attempt, index=i,
                severity=f.severity.value, mechanical_status=status[i], finding=f,
                judges=[j.id for j in pair] if pair else [], votes=[]))
        if pair is not None:
            for j in pair:
                calls += _calls_for(j, rec.worker, rec.attempt, items, questions, False)
    return JudgingPlan(judged=judged, pairs=pairs, first_calls=calls)


def call_votes(call: JudgeCall, verdict_text: str, n_questions: int) -> tuple[dict[int, str | None], str | None]:
    """Votes of one call from its sealed verdict text: None for every index the verdict does not
    validly cover. Also returns parse_verdict's error text."""
    parsed, parse_error = parse_verdict(verdict_text, call.indexes, n_questions)
    return {i: (parsed[i].overall if i in parsed else None) for i in call.indexes}, parse_error


def call_info(call: JudgeCall, error: str | None, parse_error: str | None) -> dict:
    return {"name": call.name, "judge": call.judge.id, "writer": call.writer, "attempt": call.attempt,
            "indexes": list(call.indexes), "second_opinion": call.second, "error": error,
            "parse_error": parse_error}


def _vote(plan: JudgingPlan, results: dict[str, dict[int, str | None]], judge_id: str,
          jf: JudgedFinding, second: bool) -> str | None:
    for call in (*plan.first_calls, *plan.second_calls):
        if ((call.judge.id, call.writer, call.attempt, call.second) == (judge_id, jf.writer, jf.attempt, second)
                and jf.index in call.indexes):
            return results.get(call.name, {}).get(jf.index)
    return None


def plan_second_round(plan: JudgingPlan, pool: list[WorkerSpec], results: dict[str, dict[int, str | None]],
                      questions: list[str]) -> list[JudgeCall]:
    """Records the first-round votes; findings without a pair or without an eligible second
    opinion become disputed; returns (and stores in plan) the second-opinion calls."""
    second_items: dict[tuple[str, int], list[tuple[int, Finding]]] = {}
    seconds: dict[tuple[str, int], WorkerSpec] = {}
    for jf in plan.judged:
        key = (jf.writer, jf.attempt)
        pair = plan.pairs[key]
        if pair is None:
            jf.outcome, jf.reason = "disputed", REASON_NO_PAIR
            continue
        jf.votes = [_vote(plan, results, j.id, jf, False) for j in pair]
        if not needs_second_opinion(jf.severity, *jf.votes):
            continue
        second = pick_second_opinion(jf.writer_model, pair, pool)
        if second is None:
            jf.outcome, jf.reason = "disputed", REASON_NO_SECOND
            continue
        jf.second_judge = second.id
        seconds[key] = second
        second_items.setdefault(key, []).append((jf.index, jf.finding))
    calls: list[JudgeCall] = []
    for (writer, attempt), items in second_items.items():
        calls += _calls_for(seconds[(writer, attempt)], writer, attempt, items, questions, True)
    plan.second_calls = calls
    return calls


def settle(plan: JudgingPlan, results: dict[str, dict[int, str | None]]) -> None:
    """Second-opinion votes and decide() for every finding not already disputed for want of a
    pair or second opinion. The human gate comes after this."""
    for jf in plan.judged:
        if jf.reason:
            continue
        if jf.second_judge is not None:
            jf.second_vote = _vote(plan, results, jf.second_judge, jf, True)
        jf.outcome, jf.reason = decide(jf.severity, jf.votes[0], jf.votes[1], jf.second_vote)


def apply_human_decision(jf: JudgedFinding, answer: object) -> bool:
    """Settle a disputed finding with a typed decision; False (unchanged) for anything else."""
    if jf.outcome != "disputed" or not isinstance(answer, str) or answer not in HUMAN_DECISIONS:
        return False
    jf.decision, jf.outcome = answer, HUMAN_DECISIONS[answer]
    return True
