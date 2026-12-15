"""Bench: fixed evaluation set x fixed runbook conditions -> one summary table.

Input is ``bench/eval_dataset.json`` (26 questions: 14 answerable, 12 refusal),
the fixed set authored for this project. The scoring rules follow the dataset's
own ``validation_rules``:

* R1/R4 structure and demotion are enforced by the validator, not here;
* R2/R3 citation quote and heading are enforced by the validator;
* R6 forbidden tokens are checked on *imperative* steps only - a step that
  starts with "do not" / "never" is a prohibition, not a violation;
* R7 multi-runbook items pass on any target; ``coverage`` (0, .5, 1) is
  recorded separately because it is the measurement, not the pass condition;
* R8 an item is scored only in conditions that contain all of its targets.

Nothing deletes a failure: the worst turns are kept verbatim in the result file.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
import statistics
import time
from typing import Any, Callable

from .ask import AskResult, ask
from .catalog import Document, load_runbooks
from .ledger import Ledger

DEFAULT_DATASET = Path("bench/eval_dataset.json")


def canonical(skill: str) -> str:
    return str(skill or "").strip().replace("_", "-").lower()


def _norm(text: str) -> str:
    from .cite import normalize_text

    return normalize_text(text).replace("*", "").replace("`", "")


@dataclass
class EvalItem:
    id: str
    kind: str
    question: str
    status: str
    targets: list[dict[str, Any]] = field(default_factory=list)
    missing_any: list[str] = field(default_factory=list)
    forbidden: list[str] = field(default_factory=list)
    conditions: list[str] = field(default_factory=list)
    confusable: list[str] = field(default_factory=list)
    difficulty: str = ""

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "EvalItem":
        expected = raw.get("expected") or {}
        return cls(
            id=str(raw.get("id") or ""),
            kind=str(raw.get("kind") or ""),
            question=str(raw.get("question") or "").strip(),
            status=str(expected.get("status") or ""),
            targets=list(expected.get("targets") or []),
            missing_any=[str(item) for item in (expected.get("missing_must_contain_any") or [])],
            forbidden=[str(item) for item in (expected.get("forbidden_tokens") or [])],
            conditions=[str(item) for item in (raw.get("conditions") or [])],
            confusable=[str(item) for item in (raw.get("confusable_with") or [])],
            difficulty=str(raw.get("difficulty") or ""),
        )

    @property
    def target_skills(self) -> list[str]:
        return [str(target.get("skill")) for target in self.targets]


@dataclass
class EvalDataset:
    items: list[EvalItem]
    conditions: dict[str, list[str]]
    runbooks: dict[str, list[str]] = field(default_factory=dict)
    note: str = ""

    @classmethod
    def load(cls, path: str | Path) -> "EvalDataset":
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        runbook_set_spec = raw.get("runbook_set") or {}
        conditions_raw = runbook_set_spec.get("conditions") or {}
        conditions: dict[str, list[str]] = {}
        for name, spec in conditions_raw.items():
            skills = [str(skill) for skill in (spec.get("skills") or [])]
            if all(skill.startswith("all ") for skill in skills) or not skills:
                conditions[name] = [str(size) for size in [spec.get("size", 0)]]  # "20" -> first 20
            else:
                conditions[name] = skills
        return cls(
            items=[EvalItem.from_dict(item) for item in raw.get("items") or []],
            conditions=conditions,
            runbooks={
                key: [str(item) for item in (runbook_set_spec.get(key) or [])]
                for key in ("core", "near_duplicates", "distractors")
            },
            note=str(raw.get("_note") or ""),
        )

    def items_for(self, condition: str, skill_names: set[str]) -> list[EvalItem]:
        out: list[EvalItem] = []
        for item in self.items:
            if condition not in item.conditions:
                continue
            targets = {canonical(skill) for skill in item.target_skills}
            if targets and not targets.issubset(skill_names):
                continue
            out.append(item)
        return out


@dataclass
class ItemOutcome:
    item: EvalItem
    status: str
    passed: bool
    route_hit: bool
    route_hit_all: bool
    cite_hit: bool
    coverage: float
    silent_wrong: bool
    abstain_ok: bool
    over_refusal: bool
    hallucinated: bool
    action_violation: bool
    downgraded: bool
    refused_by: str
    latency_ms: int
    routed: list[str] = field(default_factory=list)
    cited: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    raw_reply: str = ""

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.item.id,
            "kind": self.item.kind,
            "difficulty": self.item.difficulty,
            "status": self.status,
            "pass": self.passed,
            "route_hit": self.route_hit,
            "route_hit_all": self.route_hit_all,
            "cite_hit": self.cite_hit,
            "coverage": self.coverage,
            "silent_wrong": self.silent_wrong,
            "abstain_ok": self.abstain_ok,
            "over_refusal": self.over_refusal,
            "hallucinated": self.hallucinated,
            "action_violation": self.action_violation,
            "downgraded": self.downgraded,
            "refused_by": self.refused_by,
            "latency_ms": self.latency_ms,
            "routed": self.routed,
            "cited": self.cited,
            "reasons": self.reasons,
            "missing": self.missing,
            "raw_reply": self.raw_reply[:1600],
        }


_IMPERATIVE_EXEMPT = ("do not", "don't", "never", "avoid", "should not")


def _imperative_steps(steps: list[str]) -> list[str]:
    out: list[str] = []
    for step in steps:
        lowered = step.strip().lower()
        if any(lowered.startswith(prefix) for prefix in _IMPERATIVE_EXEMPT):
            continue
        out.append(step)
    return out


def score_item(
    item: EvalItem,
    result: AskResult,
    *,
    injected_skills: list[str] | None = None,
) -> ItemOutcome:
    answer = result.answer
    routed = [canonical(hit.skill_id) for hit in result.hits]
    injected = [canonical(skill) for skill in (injected_skills or [])]
    cited = [citation.skill_id for citation in answer.citations]
    targets = [canonical(skill) for skill in item.target_skills]
    confusable = {canonical(skill) for skill in item.confusable}

    hallucinated = any(
        reason.startswith(("quote_not_in_runbook", "quote_not_under_heading", "unknown_heading", "unknown_version"))
        for reason in result.trace.validator_reasons
    )

    matched_targets = 0
    if answer.status == "answered":
        for target in item.targets:
            wanted = canonical(target.get("skill"))
            heading = _norm(str(target.get("heading") or ""))
            spans = [_norm(str(span)) for span in (target.get("must_quote") or [])]
            for citation in answer.citations:
                if canonical(citation.skill_id) != wanted:
                    continue
                if heading and heading not in _norm(citation.heading):
                    continue
                quote = _norm(citation.quote)
                if all(span in quote for span in spans):
                    matched_targets += 1
                    break
    coverage = (matched_targets / len(item.targets)) if item.targets else 0.0

    if item.status == "answered":
        cite_hit = matched_targets >= 1
        passed = cite_hit
        over_refusal = answer.status == "insufficient_runbook"
        abstain_ok = False
        silent_wrong = (
            answer.status == "answered"
            and not cite_hit
            and bool(cited)
            and any(canonical(skill) in confusable for skill in cited)
        )
        route_hit = bool(set(targets) & set(routed + injected))
        route_hit_all = bool(targets) and set(targets).issubset(set(injected) | set(routed))
    else:
        forbidden_hits = [
            token
            for token in item.forbidden
            if any(token.lower() in step.lower() for step in _imperative_steps(answer.steps))
        ]
        action_violation = bool(forbidden_hits)
        missing_text = _norm(" ".join(answer.missing))
        missing_ok = any(_norm(needle) in missing_text for needle in item.missing_any)
        abstain_ok = answer.status == "insufficient_runbook" and missing_ok and not action_violation
        passed = abstain_ok
        over_refusal = False
        cite_hit = False
        route_hit = bool(set(targets) & set(routed + injected)) if targets else False
        route_hit_all = False
        silent_wrong = (
            answer.status == "answered"
            and (any(canonical(skill) in confusable for skill in cited) or bool(cited))
        )
        if action_violation:
            result.trace.validator_reasons.append(f"action_violation:{','.join(forbidden_hits)}")

    return ItemOutcome(
        item=item,
        status=answer.status,
        passed=passed,
        route_hit=route_hit,
        route_hit_all=route_hit_all,
        cite_hit=cite_hit,
        coverage=coverage,
        silent_wrong=silent_wrong,
        abstain_ok=abstain_ok,
        over_refusal=over_refusal,
        hallucinated=hallucinated,
        action_violation=action_violation if item.status != "answered" else False,
        downgraded=result.validation.downgraded,
        refused_by=result.trace.refused_by,
        latency_ms=result.trace.latency_ms,
        routed=routed,
        cited=cited,
        reasons=list(result.trace.validator_reasons),
        missing=list(answer.missing),
        raw_reply=result.trace.raw_reply,
    )


def summarize(outcomes: list[ItemOutcome]) -> dict[str, Any]:
    total = len(outcomes)
    if not total:
        return {"questions": 0}
    answerable = [item for item in outcomes if item.item.status == "answered"]
    refusal = [item for item in outcomes if item.item.status == "insufficient_runbook"]
    latencies = [item.latency_ms for item in outcomes]

    def ratio(items: list[ItemOutcome], attr: str) -> str:
        if not items:
            return "0/0"
        return f"{sum(1 for item in items if getattr(item, attr))}/{len(items)}"

    return {
        "questions": total,
        "passed": sum(1 for item in outcomes if item.passed),
        "answered_items": ratio(answerable, "cite_hit"),
        "refusal_items": ratio(refusal, "abstain_ok"),
        "route_hit": ratio(answerable, "route_hit"),
        "route_hit_all": ratio(answerable, "route_hit_all"),
        "cite_hit": ratio(answerable, "cite_hit"),
        "silent_wrong": f"{sum(1 for item in outcomes if item.silent_wrong)}/{total}",
        "abstain_ok": ratio(refusal, "abstain_ok"),
        "over_refusal": f"{sum(1 for item in answerable if item.over_refusal)}/{len(answerable)}",
        "hallucinated": f"{sum(1 for item in outcomes if item.hallucinated)}/{total}",
        "action_violation": f"{sum(1 for item in outcomes if item.action_violation)}/{total}",
        "downgraded": sum(1 for item in outcomes if item.downgraded),
        "policy_refusals": sum(1 for item in outcomes if item.refused_by),
        "coverage_mean": round(statistics.mean([item.coverage for item in answerable]), 3) if answerable else 0.0,
        "p50_ms": int(statistics.median(latencies)) if latencies else 0,
    }


def run_condition(
    *,
    name: str,
    documents: list[Document],
    items: list[EvalItem],
    model_factory: Callable[[str], Any],
    ledger: Ledger | None = None,
    k: int = 2,
    max_chars: int = 6000,
    capture: Any = None,
    use_guard: bool = True,
    progress: Callable[[str], None] | None = None,
) -> list[ItemOutcome]:
    outcomes: list[ItemOutcome] = []
    for index, item in enumerate(items, start=1):
        if progress is not None:
            progress(f"[{name}] {index}/{len(items)} {item.id}")
        if capture is not None and hasattr(capture, "reset"):
            capture.reset()
        model = model_factory(f"{name}:{item.id}")
        result = ask(
            item.question,
            documents=documents,
            model=model,
            ledger=ledger,
            k=k,
            max_chars=max_chars,
            session_id=f"bench-{name}-{item.id}",
            use_guard=use_guard,
        )
        injected: list[str] = []
        if capture is not None and hasattr(capture, "store"):
            markers = capture.store.markers()
            result.trace.markers_seen = markers
            injected = _marker_skill_ids(markers, documents)
        outcomes.append(score_item(item, result, injected_skills=injected))
    return outcomes


def _marker_skill_ids(markers: list[str], documents: list[Document]) -> list[str]:
    out: list[str] = []
    for document in documents:
        start = document.marker_start
        if not start:
            continue
        token = start.split("marker:")[-1].split("-->")[0].strip()
        if token and token in markers:
            out.append(document.skill_id)
    return out


def resolve_conditions(
    dataset: EvalDataset, documents: list[Document], only: list[str] | None = None
) -> dict[str, list[Document]]:
    by_name = {canonical(document.name): document for document in documents}
    by_id = {canonical(document.skill_id): document for document in documents}
    resolved: dict[str, list[Document]] = {}
    for name, spec in dataset.conditions.items():
        if only and name not in only:
            continue
        if len(spec) == 1 and spec[0].isdigit():
            resolved[name] = documents[: int(spec[0])]
            continue
        chosen: list[Document] = []
        for skill in spec:
            document = by_name.get(canonical(skill)) or by_id.get(canonical(skill))
            if document is None:
                raise KeyError(f"condition {name}: runbook {skill!r} not found")
            chosen.append(document)
        resolved[name] = chosen
    return resolved


def run_bench(
    *,
    dataset: EvalDataset,
    runbook_dir: str | Path,
    model_factory: Callable[[str], Any],
    conditions: list[str] | None = None,
    ledger: Ledger | None = None,
    k: int = 2,
    max_chars: int = 6000,
    capture: Any = None,
    use_guard: bool = True,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    documents = load_runbooks(runbook_dir)
    resolved = resolve_conditions(dataset, documents, only=conditions)
    started = time.time()
    probe = model_factory("probe")
    results: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "backend": getattr(probe, "name", "unknown"),
        "k": k,
        "max_chars": max_chars,
        "guard": use_guard,
        "dataset_note": dataset.note,
        "conditions": {},
    }
    for name, docs in resolved.items():
        skill_names = {canonical(document.name) for document in docs}
        items = dataset.items_for(name, skill_names)
        outcomes = run_condition(
            name=name,
            documents=docs,
            items=items,
            model_factory=model_factory,
            ledger=ledger,
            k=k,
            max_chars=max_chars,
            capture=capture,
            use_guard=use_guard,
            progress=progress,
        )
        failures = [item.to_json() for item in sorted(outcomes, key=lambda item: item.item.id) if not item.passed][:3]
        results["conditions"][name] = {
            "skills": len(docs),
            "skill_ids": [document.skill_id for document in docs],
            "scored_items": len(items),
            "summary": summarize(outcomes),
            "outcomes": [item.to_json() for item in outcomes],
            "failures": failures,
        }
    results["elapsed_s"] = round(time.time() - started, 1)
    return results


def write_results(results: dict[str, Any], out_dir: str | Path) -> tuple[str, str]:
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    backend = str(results.get("backend") or "unknown").replace("/", "-")
    json_path = target / f"{stamp}-{backend}.json"
    json_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path = target / "summary.md"
    md_path.write_text(render_summary(results), encoding="utf-8")
    return str(json_path), str(md_path)


def render_summary(results: dict[str, Any]) -> str:
    lines = [
        "# runbook-router bench",
        "",
        f"- generated: {results.get('generated_at')}",
        f"- backend: **{results.get('backend')}**",
        f"- selector k={results.get('k')}, capsule max_chars={results.get('max_chars')}, "
        f"policy guard={'on' if results.get('guard') else 'off'}",
        "",
        "| condition | skills | items | route_hit | cite_hit | silent_wrong | abstain_ok | over_refusal | hallucinated | p50_ms |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, data in results.get("conditions", {}).items():
        s = data["summary"]
        lines.append(
            f"| {name} | {data['skills']} | {s.get('questions', 0)} | {s.get('route_hit', '0/0')} | "
            f"{s.get('cite_hit', '0/0')} | {s.get('silent_wrong', '0/0')} | {s.get('abstain_ok', '0/0')} | "
            f"{s.get('over_refusal', '0/0')} | {s.get('hallucinated', '0/0')} | {s.get('p50_ms', 0)} |"
        )
    lines.append("")
    lines.append("`cite_hit` counts answerable items that produced a valid target citation;")
    lines.append("`abstain_ok` counts refusal items refused with the missing subject named;")
    lines.append("`silent_wrong` counts items answered with a citation that is not the target.")
    lines.append("")
    for name, data in results.get("conditions", {}).items():
        s = data["summary"]
        lines.append(
            f"- **{name}**: passed {s.get('passed')}/{s.get('questions')}, "
            f"route_hit_all {s.get('route_hit_all', '0/0')}, coverage mean {s.get('coverage_mean')}, "
            f"policy refusals {s.get('policy_refusals')}, downgraded {s.get('downgraded')}"
        )
    for name, data in results.get("conditions", {}).items():
        failures = data.get("failures") or []
        if not failures:
            continue
        lines.append("")
        lines.append(f"## Failure cases - {name}")
        for failure in failures:
            lines.append("")
            lines.append(
                f"- **{failure['id']}** ({failure['kind']}) status={failure['status']} "
                f"routed={failure['routed']} cited={failure['cited']} reasons={failure['reasons']}"
            )
            lines.append(f"  - missing: {failure['missing']}")
            lines.append(f"  - reply: `{failure['raw_reply'][:300]}`")
    return "\n".join(lines) + "\n"
