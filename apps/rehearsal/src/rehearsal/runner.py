"""Run one rehearsal: stage the skill in a throwaway OpenMinion home, play every case, grade, score."""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import re
import uuid
from pathlib import Path
from typing import Any, Callable

import openminion
from pydantic import BaseModel, Field, ValidationError

from . import __version__
from .agents import CheckVerdict, JudgeReport, grade, run_actor
from .casefile import Plan, load_plan
from .observe import coverage, observe, picker_sees, reply_texts
from .providers import Target
from .recorder import Recorder
from .skillfile import SkillDoc, approx_tokens, load_skill, normalize, shown_path
from .workspace import Workspace

Progress = Callable[[str], None]

# Rehearsal recognises the skill picker and the skill block by this OpenMinion version's prompt wording.
TESTED_OPENMINION = "0.1.26"


class PlanError(ValueError):
    """A rehearsal plan that cannot be run as written (the message says what to change)."""


_WARNING_WORDS = {
    "unknown_front_matter_key": "front-matter key `{x}` is not read by OpenMinion, so it is ignored",
    "h2_flattened_into_parent": "sub-heading `{x}` was flattened into its parent section",
    "companion_metadata_unavailable": "no agents/openai.yaml companion file (usually fine)",
    "unsupported_invocation_policy": "invocation policy `{x}` is not enforced by OpenMinion",
    "companion_metadata_skipped": "companion metadata skipped ({x})",
    "agent_skills_name_nonconforming": "`name` is not a valid Agent Skills name (lowercase letters, digits, hyphens)",
}


def explain_warning(code: str) -> str | None:
    """Turn an OpenMinion ingest warning code into plain words (None = nothing worth showing)."""
    if code.startswith("admission."):
        return None
    body = code.split("parse.warning:", 1)[-1]
    key, _, rest = body.partition(":")
    template = _WARNING_WORDS.get(key)
    return template.format(x=rest) if template else code


class LoadCheck(BaseModel):
    skill_id: str
    version_hash: str
    warnings: list[str]
    plain: list[str]
    structural_outcome: str | None = None
    structural_errors: list[str] = Field(default_factory=list)
    portable_ok: bool | None = None
    portable_errors: list[str] = Field(default_factory=list)
    recipe_step_count: int | None = None
    stored_snippets: dict[str, int] = Field(default_factory=dict)
    units_total: int = 0
    units_stored: int = 0
    units_not_stored: list[str] = Field(default_factory=list)


def stage(ws: Workspace, skill: SkillDoc, *, run_id: str) -> LoadCheck:
    """Run OpenMinion's own structural test, then ingest and admit the skill into the throwaway home."""
    structural = ws.structural_test(skill.folder)
    ingested = ws.ingest(skill.path)
    ws.admit(ingested, reason="rehearsal sandbox", check="rehearsal staging", evidence_ref=f"rehearsal://{run_id}/staging")
    report = structural.get("report") or {}
    bundle = (report.get("bundle_results") or [{}])[0] or {}
    portable = bundle.get("portable_conformance") or {}
    skill_id = ingested.skill_id or skill.declared_id
    snippets = {k: v for k, v in (ws.show(skill_id).get("snippets") or {}).items() if isinstance(v, str)}
    stored, partly, not_stored = coverage(skill.recipe_units(), "\n\n".join(snippets.values()))
    return LoadCheck(
        skill_id=skill_id,
        version_hash=ingested.version_hash,
        warnings=ingested.warnings,
        plain=[w for w in (explain_warning(x) for x in ingested.warnings) if w],
        structural_outcome=str(report.get("outcome") or "") or None,
        structural_errors=[str(e) for e in bundle.get("errors") or []],
        portable_ok=portable.get("ok") if isinstance(portable.get("ok"), bool) else None,
        portable_errors=[str(e) for e in portable.get("errors") or []],
        recipe_step_count=bundle.get("recipe_step_count") if isinstance(bundle.get("recipe_step_count"), int) else None,
        stored_snippets={k: approx_tokens(v) for k, v in snippets.items()},
        units_total=len(skill.recipe_units()),
        units_stored=len(stored),
        units_not_stored=partly + not_stored,
    )


class CaseResult(BaseModel):
    id: str
    request: str
    expect: str
    picked: bool | None
    picked_ids: list[str] | None
    selector_ran: bool
    trigger_ok: bool | None
    delivery_ratio: float | None
    snippet_truncated: bool
    delivered: list[str]
    partial: list[str]
    missing: list[str]
    answer: str
    run_state: str | None
    actor_error: str | None
    checks: list[CheckVerdict] | None = None
    judge_error: str | None = None
    judge_note: str | None = None
    approvals: list[dict[str, Any]] = Field(default_factory=list)
    calls: int
    prompt_tokens: int
    completion_tokens: int
    tokens_estimated: bool
    purposes: dict[str, int] = Field(default_factory=dict)
    seconds: float
    snippet_tokens: int = 0
    answer_replaced: bool = False         # OpenMinion showed something other than what the model wrote
    answer_raw: bool = False              # OpenMinion showed the model's raw tool-call JSON as the answer
    model_answer: str | None = None       # what the model wrote, kept only when it was replaced
    replaced_because: str | None = None
    checks_unseen: list[str] = Field(default_factory=list)  # failed checks whose words never reached the model
    snippet_text: str = ""                                   # the skill block exactly as the model received it
    in_other_words: list[str] = Field(default_factory=list)  # recipe parts not found verbatim whose words arrived

    @property
    def checks_passed(self) -> int:
        return sum(1 for c in self.checks or [] if c.passed)


class Score(BaseModel):
    cases: int
    trigger_accuracy: float | None
    hits: int
    misses: int
    false_alarms: int
    correct_skips: int
    unknown_triggers: int
    delivery_avg: float | None
    truncated_cases: int
    checks_passed: int
    checks_total: int
    checks_pass_rate: float | None
    avg_prompt_tokens: int
    avg_calls: float
    judge_tokens: int
    errors: int
    answers_replaced: int = 0
    answers_raw: int = 0                  # answers shown to the user as the model's raw tool-call JSON
    checks_failed_unseen: int = 0
    snippet_tokens: int = 0
    other_words_avg: float | None = None  # recipe parts not delivered verbatim whose words did arrive
    checks_unknown: int = 0               # checks that should have been graded but could not be (errors)


class Report(BaseModel):
    rehearsal_version: str
    openminion_version: str
    mode: str
    provider: str
    model: str
    started_at: str
    run_dir: str
    skill_path: str
    skill_sha256: str = ""
    skill_title: str
    skill_id: str
    skill_steps: list[str]
    skill_checks: list[str]
    skill_tokens: int
    neighbor_ids: list[str]
    picker_view: str = ""
    picker_sees: dict[str, bool | None] = Field(default_factory=dict)
    load: LoadCheck
    cases: list[CaseResult]
    score: Score
    thresholds: dict[str, float]
    verdict: str
    reasons: list[str]
    warnings: list[str] = Field(default_factory=list)
    recording: str | None = None
    replay_matches: bool | None = None    # replay mode: same result as the recorded run?
    replay_differences: list[str] = Field(default_factory=list)
    inputs_sha256: str = ""               # fingerprint of the skill, neighbours, practice requests and checks
    inputs_verified: bool | None = None   # replay mode: the recording was made with these exact inputs
    replay_notes: list[str] = Field(default_factory=list)


def inputs_digest(skill: SkillDoc, neighbors: list[SkillDoc], plan: Plan, checks: list[str]) -> str:
    """What a recording is only valid for: a replay with a different skill file, neighbour, request or check
    would answer new prompts with old replies, so recordings carry this and replays compare it."""
    payload = {
        "skill": hashlib.sha256(skill.path.read_bytes()).hexdigest(),
        "neighbors": sorted(hashlib.sha256(n.path.read_bytes()).hexdigest() for n in neighbors),
        "cases": [[c.id, c.request, c.expect] for c in plan.cases],
        "checks": list(checks),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


# What a replay must reproduce exactly (timings and paths may differ).
_RESULT_FIELDS = ("hits", "misses", "false_alarms", "correct_skips", "truncated_cases",
                  "checks_passed", "checks_total", "answers_replaced", "errors", "unknown_triggers", "checks_unknown")


def _result(score: Score, verdict: str) -> dict[str, Any]:
    return {"verdict": verdict, **{k: getattr(score, k) for k in _RESULT_FIELDS}}


def _judge_from_traffic(exchanges: list[dict[str, Any]]) -> JudgeReport | None:
    """The judge model's latest reply that is a valid JudgeReport, wherever it sits in the reply."""
    decoder = json.JSONDecoder()
    for text in reply_texts(exchanges):
        for start in [m.start() for m in re.finditer(r"\{", text)]:
            try:
                data, _ = decoder.raw_decode(text[start:])
            except json.JSONDecodeError:
                continue
            if isinstance(data, dict) and isinstance(data.get("verdicts"), list):
                try:
                    return JudgeReport.model_validate(data)
                except ValidationError:
                    continue
    return None


def same_answer(model_answer: str, shown: str) -> bool:
    """Did the user see the model's own answer? OpenMinion may trim it or add a speaker prefix. With no model
    answer to compare there is nothing to say (True); a blank shown while the model answered is a swap."""
    a, b = " ".join(model_answer.split()), " ".join(shown.split())
    if not a:
        return True
    if not b:
        return False
    return a[:80] in b or b[:80] in a


_RAW_REPLY = re.compile(r'\A\s*(?:[^\n{]{0,40}\n)?\{\s*"answer"\s*:')


def raw_reply_shown(shown: str) -> bool:
    """Did the user see the model's raw tool-call JSON? That happens when the model writes its `respond` call
    as plain text instead of calling the tool, and OpenMinion passes the text through as the answer."""
    return bool(_RAW_REPLY.match(shown or ""))


def _unseen_failures(verdicts: list[CheckVerdict] | None, skill_checks: list[str], reached: list[str]) -> list[str]:
    """Failed checks that are the skill's own and reached the model neither verbatim nor in other words.
    `reached` holds recipe-part labels ("check: ...") from coverage plus `in_other_words`."""
    def key(text: str) -> str:
        return normalize(text).rstrip(".")
    own = {key(c) for c in skill_checks}
    got = {key(r.split(": ", 1)[1]) for r in reached if r.startswith("check: ")}
    return [v.check for v in verdicts or [] if not v.passed and key(v.check) in own and key(v.check) not in got]


def _unknown_checks(cases: list[CaseResult], checks: list[str]) -> int:
    """Checks a should-use answer was due to be graded on but could not be: the pick could not be read, the
    agent or the judge failed. Unknown is not failed, and not passed either."""
    return sum(len(checks) for c in cases if c.expect == "use" and not c.checks and c.picked is not False
               and (c.picked is None or c.actor_error or c.judge_error))


def _score(cases: list[CaseResult], judge_tokens: int, checks: list[str] | None = None) -> Score:
    judged = [c for c in cases if c.trigger_ok is not None]
    hits = sum(1 for c in cases if c.expect == "use" and c.picked)
    misses = sum(1 for c in cases if c.expect == "use" and c.picked is False)
    false_alarms = sum(1 for c in cases if c.expect == "skip" and c.picked)
    skips = sum(1 for c in cases if c.expect == "skip" and c.picked is False)
    ratios = [c.delivery_ratio for c in cases if c.delivery_ratio is not None]
    passed = sum(c.checks_passed for c in cases if c.checks)
    total = sum(len(c.checks) for c in cases if c.checks)
    n = max(1, len(cases))
    return Score(
        cases=len(cases),
        trigger_accuracy=(sum(1 for c in judged if c.trigger_ok) / len(judged)) if judged else None,
        hits=hits, misses=misses, false_alarms=false_alarms, correct_skips=skips,
        unknown_triggers=len(cases) - len(judged),
        delivery_avg=(sum(ratios) / len(ratios)) if ratios else None,
        truncated_cases=sum(1 for c in cases if c.snippet_truncated),
        checks_passed=passed, checks_total=total,
        checks_pass_rate=(passed / total) if total else None,
        avg_prompt_tokens=round(sum(c.prompt_tokens for c in cases) / n),
        avg_calls=round(sum(c.calls for c in cases) / n, 1),
        judge_tokens=judge_tokens,
        errors=sum(1 for c in cases if c.actor_error or c.judge_error),
        answers_replaced=sum(1 for c in cases if c.answer_replaced),
        answers_raw=sum(1 for c in cases if c.answer_raw),
        checks_failed_unseen=sum(len(c.checks_unseen) for c in cases),
        snippet_tokens=max((c.snippet_tokens for c in cases), default=0),
        other_words_avg=(sum(len(c.in_other_words) / max(1, len(c.delivered) + len(c.partial) + len(c.missing))
                             for c in seen) / len(seen)) if (seen := [c for c in cases if c.delivery_ratio is not None]) else None,
        checks_unknown=_unknown_checks(cases, checks or []),
    )


def _verdict(score: Score, plan: Plan, checks: list[str], cases: list[CaseResult]) -> tuple[str, list[str], list[str]]:
    """PASS / FAIL / INCONCLUSIVE, about the skill. Problems that belong to OpenMinion go in the warnings.

    Cases Rehearsal could not read (an unreadable pick, a provider error, a failed judge) are neither right nor
    wrong: FAIL means the skill misses a threshold even if every unknown went its way, PASS means it meets
    them even if every unknown went against it, and INCONCLUSIVE is the gap between the two."""
    t = plan.thresholds
    n = len(cases)
    right = score.hits + score.correct_skips
    unknown_picks = score.unknown_triggers
    unknown_checks = score.checks_unknown if checks else 0
    graded = score.checks_total + unknown_checks

    def misses(best: bool) -> list[str]:
        out: list[str] = []
        acc = (right + (unknown_picks if best else 0)) / n if n else 0.0
        if acc < t.trigger_accuracy:
            out.append(f"skill picked correctly in {right} of {n} cases ({right / n if n else 0:.0%}; "
                       f"needs {t.trigger_accuracy:.0%})" + (f"; {unknown_picks} could not be read" if unknown_picks else ""))
        if not checks:
            return out
        if graded == 0:
            out.append("no answer was graded against the skill's checks (it was never picked for a should-use request)")
            return out
        rate = (score.checks_passed + (unknown_checks if best else 0)) / graded
        if rate < t.checks_pass_rate:
            if not best or not unknown_checks:
                why = f"answers passed {score.checks_pass_rate or 0:.0%} of the skill's checks (needs {t.checks_pass_rate:.0%})"
                failed = score.checks_total - score.checks_passed
                if score.checks_failed_unseen:
                    why += f"; {score.checks_failed_unseen} of the {failed} failed checks never reached the model"
            else:
                why = (f"answers passed {score.checks_passed} of {score.checks_total} graded checks; even if the "
                       f"{unknown_checks} ungraded ones passed, that is {rate:.0%} (needs {t.checks_pass_rate:.0%})")
            out.append(why)
        return out

    reasons = misses(best=True)
    if reasons:
        verdict = "FAIL"
    elif worst := misses(best=False):
        verdict = "INCONCLUSIVE"
        unread = ([f"{unknown_picks} pick(s) could not be read"] if unknown_picks else []) + \
                 ([f"{unknown_checks} check(s) could not be graded"] if unknown_checks else [])
        reasons = [f"{' and '.join(unread)}, and the result depends on them: {'; '.join(worst)}"]
        if score.errors:
            reasons.append(f"{score.errors} case(s) ended in an error; run the rehearsal again")
    else:
        verdict = "PASS"

    warnings: list[str] = []
    if score.errors and verdict != "INCONCLUSIVE":
        warnings.append(f"{score.errors} case(s) ended in an error (provider, timeout or judge); their results are unknown.")
    replaced = [c for c in cases if c.answer_replaced]
    if replaced:
        shown = " ".join(replaced[0].answer.split())
        because = next((c.replaced_because for c in replaced if c.replaced_because), None)
        warnings.append(
            f"OpenMinion replaced {len(replaced)} of {len(cases)} answers with a canned reply "
            f"(\"{shown[:70]}{'…' if len(shown) > 70 else ''}\")" + (f"; {because}" if because else "")
            + ". That is an OpenMinion problem (issues #719, #895), not the skill; the judge graded what the model wrote.")
    if score.answers_raw:
        warnings.append(
            f"OpenMinion showed {score.answers_raw} of {len(cases)} answers as the model's raw tool-call JSON: the "
            "model wrote its `respond` call as text, and the user saw the JSON. The judge graded that text.")
    if score.truncated_cases:
        warnings.append(
            f"OpenMinion gave the model only ~{score.snippet_tokens} tokens of the skill and cut the rest. "
            "Put what the model must follow, the checks especially, at the very start of the skill.")
    return verdict, reasons, warnings


def _version_warnings() -> list[str]:
    if openminion.__version__ == TESTED_OPENMINION:
        return []
    return [f"Rehearsal reads OpenMinion {TESTED_OPENMINION}'s prompts; this run used OpenMinion "
            f"{openminion.__version__}. If picks show as unknown or the recipe as 0%, those prompts changed."]


def _neighbors(skill: SkillDoc, neighbors: list[SkillDoc], progress: Progress) -> list[SkillDoc]:
    """Drop a neighbour that is the skill itself or a repeat; refuse one that claims the skill's id (OpenMinion
    would store it in the skill's place, and the rehearsal would test the wrong file)."""
    seen = {skill.path.resolve()}
    kept: list[SkillDoc] = []
    for n in neighbors:
        where = n.path.resolve()
        if where in seen:
            progress(f"neighbour {n.path} is the skill itself or is listed twice; skipped")
            continue
        if n.declared_id.lower() == skill.declared_id.lower():
            raise PlanError(f"neighbour {n.path} declares the same skill id `{n.declared_id}` as the skill under test; "
                            "give one of them another id")
        seen.add(where)
        kept.append(n)
    return kept


def rehearse(
    plan_path: str | Path,
    *,
    target: Target | None = None,
    replay: str | Path | None = None,
    stub: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    out_dir: str | Path = ".rehearsal/runs",
    actor_timeout: float = 600.0,   # generous: a paced free tier plus provider back-off can take minutes
    judge_timeout: float = 600.0,
    progress: Progress = lambda _msg: None,
) -> Report:
    if sum(x is not None for x in (target, replay, stub)) != 1:
        raise ValueError("rehearse needs exactly one of: a live target, a recording to replay, or the stub model")
    plan, base = load_plan(plan_path)
    skill: SkillDoc = load_skill(base / plan.skill)
    neighbors = _neighbors(skill, [load_skill(base / n) for n in plan.neighbors], progress)
    checks = plan.checks or skill.checks
    digest = inputs_digest(skill, neighbors, plan, checks)

    started = _dt.datetime.now(_dt.timezone.utc)
    run_id = started.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    run_dir = Path(out_dir).resolve() / f"{run_id}-{skill.declared_id}"
    ws = Workspace(run_dir / "workspace")

    replay_meta: dict[str, Any] = {}
    if stub is not None:
        recorder = Recorder(responder=stub, local_key=ws.local_key)
        provider, model = "stub", "rehearsal-stub"
    elif replay is not None:
        restore = {"{REHEARSAL_SANDBOX}": str(ws.sandbox), "{REHEARSAL_WORKSPACE}": str(ws.root)}
        replay_meta, replay_exchanges = Recorder.load(replay, restore=restore)
        recorder = Recorder(replay=replay_exchanges, local_key=ws.local_key)
        provider, model = f"replay of {replay_meta.get('provider', '?')}", str(replay_meta.get("model") or "replay")
    else:
        assert target is not None
        recorder = Recorder(upstream_base_url=target.base_url, api_key=target.api_key, pace_seconds=target.pace_seconds,
                            local_key=ws.local_key)
        provider, model = target.provider, target.model

    base_url = recorder.start()
    try:
        ws.activate()
        progress(f"staging a throwaway OpenMinion home in {shown_path(ws.root)}")
        ws.configure(base_url=base_url, model=model)
        load = stage(ws, skill, run_id=run_id)
        neighbor_loads = [stage(ws, n, run_id=run_id) for n in neighbors]
        skill_id = load.skill_id
        clash = next((n for n, nl in zip(neighbors, neighbor_loads) if nl.skill_id.lower() == skill_id.lower()), None)
        if clash is not None:
            raise PlanError(f"neighbour {clash.path} is stored by OpenMinion under the same skill id `{skill_id}` as the "
                            "skill under test, so it would replace it; give one of them another id")
        responder = getattr(recorder, "_responder", None)
        from .stub import StubModel, keywords_for, pick_by_keywords, pick_first
        if isinstance(responder, StubModel) and responder.pick is pick_first:
            # Offline demo: pick the skill when a request shares words with its title or triggers.
            responder.pick = pick_by_keywords(skill_id, keywords_for(skill.title, skill.triggers))
        progress(f"skill `{skill_id}` staged ({len(load.plain)} load warning(s)); playing {len(plan.cases)} case(s) on {model}")

        cases: list[CaseResult] = []
        judge_tokens = 0
        picker_view = ""
        for i, case in enumerate(plan.cases, 1):
            lane = f"case:{case.id}"
            recorder.lane = lane
            progress(f"[{i}/{len(plan.cases)}] {case.id}: {case.request[:70]}")
            actor = run_actor(str(ws.config_path), case.request, session_id=f"rh-{run_id}-{case.id}", timeout=actor_timeout)
            obs = observe(recorder.lane_exchanges(lane), skill, skill_id)
            picker_view = picker_view or obs.picker_view
            if obs.snippet_seen or obs.picked(skill_id):
                picked: bool | None = True
            elif not obs.selector_ran or obs.picked_ids is not None:
                picked = False
            else:
                picked = None  # the picker answered something we could not read
            if actor.error and obs.calls == 0:
                picked = None
            trigger_ok = None if picked is None else (picked == (case.expect == "use"))

            # OpenMinion can swap the model's answer for a canned reply (issues #719, #895). Spot it, and grade
            # what the model wrote: that is what the skill shaped.
            replaced = bool(obs.model_answer) and not actor.error and not same_answer(obs.model_answer or "", actor.text)
            raw = not replaced and not actor.error and raw_reply_shown(actor.text)
            answer = (obs.model_answer or "") if replaced else actor.text

            verdicts: list[CheckVerdict] | None = None
            judge_error = None
            judge_note = None
            if case.expect == "use" and picked and checks and not actor.error and not answer.strip():
                # the agent picked the skill and answered with nothing: every check fails, no judge needed
                verdicts = [CheckVerdict(check=c, passed=False, evidence="the answer was empty") for c in checks]
            elif case.expect == "use" and picked and checks and not actor.error:
                judge_lane = f"judge:{case.id}"
                recorder.lane = judge_lane
                g = grade(str(ws.config_path), request=case.request, answer=answer, checks=checks, timeout=judge_timeout,
                          recover=lambda: _judge_from_traffic(recorder.lane_exchanges(judge_lane)))
                verdicts, judge_error, judge_note = (g.verdicts or None), g.error, g.note
                judge_obs = observe(recorder.lane_exchanges(f"judge:{case.id}"), skill, skill_id)
                judge_tokens += judge_obs.prompt_tokens + judge_obs.completion_tokens

            cases.append(CaseResult(
                id=case.id, request=case.request, expect=case.expect,
                picked=picked, picked_ids=obs.picked_ids, selector_ran=obs.selector_ran, trigger_ok=trigger_ok,
                delivery_ratio=obs.delivery_ratio, snippet_truncated=obs.snippet_truncated,
                delivered=obs.delivered, partial=obs.partial, missing=obs.missing,
                answer=actor.text, run_state=actor.run_state, actor_error=actor.error,
                checks=verdicts, judge_error=judge_error, judge_note=judge_note,
                approvals=[a.__dict__ for a in actor.approvals],
                calls=obs.calls, prompt_tokens=obs.prompt_tokens, completion_tokens=obs.completion_tokens,
                tokens_estimated=obs.tokens_estimated, purposes=actor.purposes, seconds=round(actor.seconds, 1),
                snippet_tokens=obs.snippet_tokens if obs.snippet_seen else 0,
                answer_replaced=replaced, answer_raw=raw, model_answer=obs.model_answer if replaced else None,
                replaced_because=obs.model_note if replaced else None,
                checks_unseen=_unseen_failures(verdicts, skill.checks, obs.delivered + obs.in_other_words),
                snippet_text=obs.snippet_text, in_other_words=obs.in_other_words,
            ))

        early_warnings = _version_warnings()
        if cases and sum(c.calls for c in cases) and not any(c.selector_ran or c.picked for c in cases):
            # Not one call looked like OpenMinion's skill picker and the skill never showed up: the prompts
            # changed (another OpenMinion version) or the catalog was empty. "Not picked" would be a guess.
            for c in cases:
                if c.picked is False:
                    c.picked, c.trigger_ok = None, None
            early_warnings.append("Rehearsal did not recognise OpenMinion's skill picker in any model call, so it "
                                  "cannot tell whether the skill was picked (picks are marked unknown).")
        score = _score(cases, judge_tokens, checks)
        verdict, reasons, warnings = _verdict(score, plan, checks, cases)
        warnings = early_warnings + warnings
        result = _result(score, verdict)
        replay_matches: bool | None = None
        differences: list[str] = []
        notes: list[str] = []
        inputs_verified: bool | None = None
        if recorder.mode == "replay":
            if replay_meta.get("inputs_sha256"):
                inputs_verified = replay_meta["inputs_sha256"] == digest
                if not inputs_verified:
                    differences.append("the skill, a neighbour, the practice requests or the checks changed since this "
                                       "recording, so its replies answer different prompts")
            else:
                notes.append("this recording predates input fingerprints (Rehearsal 0.1.0), so the replay cannot "
                             "confirm the skill and plan are the ones recorded")
            unused = recorder.unused_replay()
            if unused:
                notes.append(f"{sum(unused.values())} recorded call(s) were not asked for again "
                             f"({', '.join(f'{k}: {v}' for k, v in sorted(unused.items()))})")
            if recorder.replay_mismatches:
                notes.append(f"{recorder.replay_mismatches} call(s) had no recorded call of the same kind left and were "
                             "answered in recorded order")
            if isinstance(replay_meta.get("result"), dict):
                recorded = replay_meta["result"]
                differences += [f"{k}: recorded {recorded[k]!r}, replayed {v!r}" for k, v in result.items()
                                if k in recorded and recorded[k] != v]
                replay_matches = not differences
        recording_path = None
        if recorder.mode == "live":
            recording_path = run_dir / "recording.jsonl"
            recorder.save(recording_path, aliases=ws.path_aliases(), meta={"provider": provider, "model": model, "skill_id": skill_id,
                                                "openminion": openminion.__version__, "rehearsal": __version__,
                                                "recorded_at": started.isoformat(), "result": result,
                                                "inputs_sha256": digest})
        report = Report(
            rehearsal_version=__version__, openminion_version=openminion.__version__, mode=recorder.mode,
            provider=provider, model=model, started_at=started.isoformat(), run_dir=str(run_dir),
            skill_path=str(skill.path.resolve()), skill_sha256=hashlib.sha256(skill.path.read_bytes()).hexdigest(),
            skill_title=skill.title, skill_id=skill_id,
            skill_steps=skill.steps, skill_checks=checks, skill_tokens=skill.approx_tokens,
            neighbor_ids=[n.skill_id for n in neighbor_loads], load=load,
            picker_view=picker_view, picker_sees=picker_sees(skill, picker_view), cases=cases, score=score,
            thresholds=plan.thresholds.model_dump(), verdict=verdict, reasons=reasons, warnings=warnings,
            recording=str(recording_path) if recording_path else None,
            replay_matches=replay_matches, replay_differences=differences,
            inputs_sha256=digest, inputs_verified=inputs_verified, replay_notes=notes,
        )
        (run_dir / "report.json").write_text(report.model_dump_json(indent=2), encoding="utf-8")
        return report
    finally:
        recorder.stop()
        ws.close()


# ---------------------------------------------------------------------------------------------
# rehearse check: no key, no network
# ---------------------------------------------------------------------------------------------
class SkillCheck(BaseModel):
    path: str
    title: str
    skill_id: str | None = None
    load: LoadCheck | None = None
    error: str | None = None
    picked: bool | None = None
    delivery_ratio: float | None = None
    snippet_truncated: bool = False
    snippet_tokens: int = 0
    skill_tokens: int = 0
    delivered: list[str] = Field(default_factory=list)
    partial: list[str] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)
    calls: int = 0
    prompt_tokens: int = 0
    picker_view: str = ""
    picker_sees: dict[str, bool | None] = Field(default_factory=dict)
    snippet_text: str = ""
    in_other_words: list[str] = Field(default_factory=list)


class CheckReport(BaseModel):
    rehearsal_version: str
    openminion_version: str
    started_at: str
    run_dir: str
    skills: list[SkillCheck]
    warnings: list[str] = Field(default_factory=list)


def check_skills(
    paths: list[str | Path],
    *,
    out_dir: str | Path = ".rehearsal/checks",
    actor_timeout: float = 120.0,
    progress: Progress = lambda _msg: None,
) -> CheckReport:
    """Load each skill into a throwaway OpenMinion home and play one turn against the local stub model,
    which always picks that skill. Shows what OpenMinion keeps from the file and how much of the recipe
    reaches the model, for free. Whether a real model picks and follows the skill is `rehearse run`'s job."""
    from .stub import StubModel, pick_only

    started = _dt.datetime.now(_dt.timezone.utc)
    run_id = started.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    run_dir = Path(out_dir).resolve() / f"{run_id}-check"
    stub = StubModel()
    recorder = Recorder(responder=stub)
    base_url = recorder.start()
    results: list[SkillCheck] = []
    ws = Workspace(run_dir / "workspace")
    try:
        ws.activate()
        ws.configure(base_url=base_url, model="rehearsal-stub")
        for n, path in enumerate(paths, 1):
            try:
                skill = load_skill(path)
            except Exception as exc:
                results.append(SkillCheck(path=str(path), title=Path(path).name, error=f"cannot read: {exc}"))
                continue
            item = SkillCheck(path=str(skill.path), title=skill.title, skill_tokens=skill.approx_tokens)
            progress(f"[{n}/{len(paths)}] {skill.title}")
            try:
                load = stage(ws, skill, run_id=run_id)
            except Exception as exc:
                item.error = f"OpenMinion did not accept it: {str(exc)[-300:]}"
                results.append(item)
                continue
            item.skill_id, item.load = load.skill_id, load
            stub.pick = pick_only(load.skill_id)
            lane = f"check:{load.skill_id}"
            recorder.lane = lane
            # Do not name the skill: a request that names it is matched directly and skips the picker call.
            ask = skill.description or (skill.triggers[0] if skill.triggers else f"Help me with {skill.title.lower()}.")
            actor = run_actor(str(ws.config_path), ask, session_id=f"rh-{run_id}-{n}", timeout=actor_timeout)
            obs = observe(recorder.lane_exchanges(lane), skill, load.skill_id)
            item.picked = obs.picked(load.skill_id) or obs.snippet_seen
            item.delivery_ratio, item.snippet_truncated, item.snippet_tokens = obs.delivery_ratio, obs.snippet_truncated, obs.snippet_tokens
            item.delivered, item.partial, item.missing = obs.delivered, obs.partial, obs.missing
            item.snippet_text, item.in_other_words = obs.snippet_text, obs.in_other_words
            item.calls, item.prompt_tokens = obs.calls, obs.prompt_tokens
            item.picker_view, item.picker_sees = obs.picker_view, picker_sees(skill, obs.picker_view)
            if actor.error:
                item.error = actor.error
            results.append(item)
    finally:
        recorder.stop()
        ws.close()
    report = CheckReport(rehearsal_version=__version__, openminion_version=openminion.__version__,
                         started_at=started.isoformat(), run_dir=str(run_dir), skills=results,
                         warnings=_version_warnings())
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "check.json").write_text(report.model_dump_json(indent=2), encoding="utf-8")
    return report
