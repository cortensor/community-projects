"""ChangeWatch pipeline: collect -> delegate -> compose -> gated publish.

Stage map (each stage names the OpenMinion building block it exercises):

0. collect   deterministic git tools (no model) — facts first
1. ground    coordinator Agent, tools + forced_tools, named session
2. delegate  one bounded subagent() per file cluster, output_type-validated
3. compose   coordinator Agent with output_type=ReportIntro, same session;
             the previous run's profile is loaded from disk and passed in
             explicitly (session recall proved unreliable — FINDINGS.md F5)
4. publish   Handoff to a separate publisher Agent, gated by an
             approval_callback; only the publisher holds the WRITE tool
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from openminion import (
    Agent,
    Handoff,
    ProviderError,
    TurnTimeoutError,
    subagent,
)

from .clustering import cluster_files
from .gittools import (
    collect_change_facts,
    get_change_summary,
    get_file_diff,
    set_tool_context,
)
from .models import ChangeWatchReport, FileClusterReview, ReportIntro
from .publish import (
    fallback_allowed,
    file_matches_markdown,
    publish_session_id,
    stage_output_path,
    stage_report_content,
    write_report,
    write_staged_report,
)
from .report import (
    deterministic_delta,
    headline_is_echo,
    render_report,
    select_previous_profile,
)
from .structured import run_structured

COORDINATOR_INSTRUCTIONS = (
    "You are ChangeWatch, a change-impact analyst. You only state facts that "
    "come from the git tools or from reviewer results given to you. You never "
    "invent diff content, file names, or test results."
)

REVIEWER_INSTRUCTIONS = (
    "You are a bounded code reviewer for one cluster of changed files. Read "
    "the diff you are given and return the structured review exactly in the "
    "requested JSON shape. Judge risk by behaviour change: public API or "
    "data-format changes, deletions, and missing tests raise risk; docs and "
    "test-only changes lower it."
)

PUBLISHER_INSTRUCTIONS = (
    "You are the ChangeWatch publisher. When you receive a handoff asking "
    "you to publish, call the write_report tool (it writes the staged "
    "report), then reply with the tool's result. Never edit the report."
)

TRANSFER_TOOL = "transfer_to_publisher"
SUBAGENT_TIMEOUT_SECONDS = 1800
RUN_TIMEOUT_SECONDS = 3600


@dataclass
class RunLog:
    path: Path
    lines: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    stage_seconds: dict[str, float] = field(default_factory=dict)

    def log(self, message: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        line = f"[{stamp}] {message}"
        self.lines.append(line)
        print(line, flush=True)

    def error(self, stage: str, exc: BaseException) -> None:
        entry = f"{stage}: {type(exc).__name__}: {exc}"
        self.errors.append(entry)
        self.log(f"ERROR {entry}")

    def flush(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text("\n".join(self.lines) + "\n", encoding="utf-8")


def _doctor_summary(venv_openminion: str | None) -> str:
    """First line of `openminion doctor` output, for the report header."""
    exe = venv_openminion or "openminion"
    try:
        proc = subprocess.run(
            [exe, "doctor"],
            capture_output=True,
            text=True,
            timeout=120,
        )
        lines = (proc.stdout or "").splitlines()
        for line in lines:
            if line.startswith("doctor:"):
                return line.strip()
        return f"doctor summary line not found (rc={proc.returncode})"
    except Exception as exc:  # diagnostics must never kill a run
        return f"doctor unavailable: {type(exc).__name__}: {exc}"


def _approval_callback(allow: bool, log: RunLog):
    """Gate the handoff (and only the handoff) to the publisher.

    The publisher's own write_report call is its job, so it is allowed and
    logged; anything else unexpected is denied.
    """
    consumed = False

    def decide(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        nonlocal consumed
        if tool_name == "write_report":
            log.log(f"approval: publisher write_report call observed ({approval_id})")
            return True
        if tool_name != TRANSFER_TOOL:
            log.log(f"approval: DENY unexpected tool {tool_name} ({approval_id})")
            return False
        if not allow:
            log.log(f"approval: DENY handoff to publisher ({approval_id})")
            return False
        if consumed:
            log.log(f"approval: DENY second handoff, allowance used ({approval_id})")
            return False
        consumed = True
        log.log(f"approval: ALLOW handoff to publisher ({approval_id})")
        return True

    return decide


_RISK_ORDER = {"low": 0, "medium": 1, "high": 2, "critical": 3}


def _fallback_intro(
    repo_name: str,
    range_spec: str,
    reviews: list[FileClusterReview],
    previous_profile: str,
) -> ReportIntro:
    """Deterministic intro from validated reviews only (compose fallback).

    No model text is involved: the risk is the highest cluster risk, the
    delta is a mechanical diff against the previous run's profile, and the
    recommendations come straight from the reviews' tests_missing lists.
    """
    overall = "low"
    for review in reviews:
        if _RISK_ORDER.get(review.risk_level, 0) > _RISK_ORDER[overall]:
            overall = review.risk_level
    delta = ""
    if previous_profile:
        try:
            prev = json.loads(previous_profile)
            prev_risk = {
                c["cluster"]: c.get("risk_level", "low")
                for c in prev.get("clusters", [])
            }
        except (ValueError, AttributeError, KeyError):
            prev_risk = {}
        parts = []
        for review in reviews:
            old = prev_risk.get(review.cluster)
            if old is None:
                parts.append(f"new cluster {review.cluster} ({review.risk_level})")
            elif old != review.risk_level:
                parts.append(
                    f"{review.cluster} risk {old} -> {review.risk_level}"
                )
        for name in prev_risk:
            if name not in {r.cluster for r in reviews}:
                parts.append(f"cluster {name} no longer changed")
        delta = "; ".join(parts)
    recommendations: list[str] = []
    for review in reviews:
        for missing in review.tests_missing:
            recommendations.append(
                f"Add a test for: {missing} (cluster {review.cluster})"
            )
    return ReportIntro(
        headline=(
            f"{repo_name} {range_spec}: {len(reviews)} cluster(s) reviewed, "
            f"highest risk {overall}"
        ),
        overall_risk=overall,  # type: ignore[arg-type]
        delta_since_last_run=delta,
        recommendations=recommendations[:5],
    )


def run_changewatch(
    repo: str,
    range_spec: str,
    out_path: str,
    *,
    approve_writes: bool,
    demo_gate: bool = False,
    model: str | None = None,
    provider_label: str = "ollama / qwen2.5:1.5b",
    openminion_exe: str | None = None,
    log_path: str | None = None,
) -> dict[str, Any]:
    """Run the full pipeline. Returns a summary dict; raises on hard failure."""
    started = time.time()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    log = RunLog(path=Path(log_path or f"runs/run-{stamp}.log"))
    summary: dict[str, Any] = {"published": False, "log": str(log.path)}

    # -- stage 0: deterministic collection ----------------------------------
    t0 = time.time()
    facts = collect_change_facts(repo, range_spec)
    set_tool_context(facts.repo, range_spec)
    clusters = cluster_files(facts)
    log.stage_seconds["collect"] = time.time() - t0
    log.log(
        f"collect: repo={facts.repo_name} range={range_spec} "
        f"commits={len(facts.commits)} files={len(facts.files)} "
        f"clusters={[c.name for c in clusters]}"
    )
    session_id = f"changewatch-{facts.repo_name}"
    summary["session_id"] = session_id
    summary["facts"] = facts.model_dump()

    header = [
        f"openminion doctor: {_doctor_summary(openminion_exe)}",
        f"provider/model: {provider_label}",
        f"session: {session_id}",
        f"range: {range_spec} on {facts.repo}",
    ]

    reviews: list[FileClusterReview] = []
    review_failures: list[str] = []

    with Agent(
        name="publisher",
        instructions=PUBLISHER_INSTRUCTIONS,
        tools=[write_report],
        model=model,
    ) as publisher:
        # -- stage 1: grounding ---------------------------------------------
        # Evidence-first: the SDK's freshness guard refused the original
        # wording (runs/run1-cli.out: llm_calls 3, tool_calls 0 — see
        # FINDINGS.md F7), and the `tool <name>` direct-request form does
        # not execute on this provider/model (runs/probe_direct_tool.py:
        # entry call answered in prose, tool_calls 0). So the summary is
        # collected deterministically from the same function the tool wraps,
        # and the coordinator narrates from the inlined evidence. The
        # narration is best-effort: the ground text is only logged, nothing
        # downstream consumes it, so a narration failure must not kill a
        # run whose evidence is already in hand.
        t0 = time.time()
        with Agent(
            name="coordinator",
            instructions=COORDINATOR_INSTRUCTIONS,
            tools=[get_change_summary, get_file_diff],
            forced_tools=["get_change_summary"],
            session_id=session_id,
            model=model,
        ) as coordinator:
            evidence = get_change_summary()
            log.log(
                f"ground: deterministic evidence collected "
                f"({len(evidence)} chars, {len(facts.commits)} commits, "
                f"{len(facts.files)} files)"
            )
            try:
                ground = coordinator.run(
                    f"Repository {facts.repo_name}, change range {range_spec}. "
                    "The change summary below was already collected from "
                    "local git. Use only these facts and write a short "
                    "overview of the change set in at most three sentences. "
                    "Do not add facts beyond the summary.\n\n"
                    f"Change summary:\n{evidence}",
                    timeout_seconds=RUN_TIMEOUT_SECONDS,
                )
                log.log(f"ground: {ground.text.strip()[:300]}")
                if ground.stats:
                    log.log(f"ground stats: {json.dumps(ground.stats)[:300]}")
            except (ProviderError, TurnTimeoutError) as exc:
                log.error("ground", exc)
                log.log(
                    "ground: narration failed; continuing with the "
                    "deterministic evidence already collected"
                )
            log.stage_seconds["ground"] = time.time() - t0

            # -- stage 2: delegated cluster reviews --------------------------
            # The SDK's output_type= path does not reliably produce valid
            # JSON from the 1.5B local model (run 1: three attempts returned
            # an internal decide payload, a freshness refusal, and a
            # runtime-stats dump). Reviewers therefore get prose + one
            # literal JSON example, and the reply is extracted + validated
            # by changewatch.structured (see FINDINGS.md F8).
            t0 = time.time()
            for cluster in clusters:
                reviewer = subagent(
                    coordinator,
                    name=f"reviewer-{cluster.name}",
                    instructions=REVIEWER_INSTRUCTIONS,
                    tools=[],
                    timeout_seconds=SUBAGENT_TIMEOUT_SECONDS,
                )
                example = (
                    '{"cluster": "'
                    + cluster.name
                    + '", "summary": "<one or two sentences>", '
                    '"risk_level": "low", "behavior_changes": [], '
                    '"tests_touched": [], "tests_missing": [], '
                    '"notable_files": []}'
                )
                prompt = (
                    f"Cluster: {cluster.name}\n"
                    f"Files: {', '.join(cluster.files)}\n\n"
                    f"Diff:\n{cluster.diff}\n\n"
                    "Read the diff and judge risk by behaviour change: "
                    "public API or data-format changes, deletions, and "
                    "missing tests raise risk; docs and test-only changes "
                    "lower it. tests_touched lists test files inside this "
                    "cluster; tests_missing lists behaviour changes that "
                    "have no matching test change in this cluster.\n\n"
                    "Reply with ONLY the JSON object, no other text, "
                    "exactly in this shape:\n"
                    f"{example}"
                )
                review: FileClusterReview | None = None
                try:
                    review = run_structured(
                        reviewer,
                        prompt,
                        FileClusterReview,
                        example_json=example,
                        label=f"review[{cluster.name}]",
                        log=log,
                        attempts=2,
                        timeout_seconds=SUBAGENT_TIMEOUT_SECONDS,
                    )
                except (ProviderError, TurnTimeoutError, ValueError) as exc:
                    log.error(f"review[{cluster.name}]", exc)
                except ValidationError as exc:
                    log.error(f"review[{cluster.name}]", exc)
                if review is None:
                    review_failures.append(
                        f"cluster {cluster.name}: reviewer produced no valid "
                        "review after retries"
                    )
                else:
                    reviews.append(review)
                    log.log(
                        f"review[{cluster.name}]: risk={review.risk_level} "
                        f"summary={review.summary[:120]}"
                    )
            log.stage_seconds["delegate"] = time.time() - t0

        # -- stage 3: compose -------------------------------------------------
        # Cross-run memory is carried explicitly: our session-recall probe
        # (FINDINGS.md F5) showed a same-session recall in a new process
        # confabulating despite the fact sitting in the persisted
        # transcript, so the previous run's structured profile is loaded
        # from disk and handed to the composer as data.
        t0 = time.time()
        # Profiles are stored one file per range: re-running the same
        # range must not make a run its own "previous run" (run 2d read
        # run 2c's v2..v3 profile and wrote the delta "Since v2..v3"
        # for a v2..v3 report). The previous profile is the newest
        # stored profile whose range differs from this run's.
        profile_path = Path(f"runs/profiles/{facts.repo_name}-{range_spec}.json")
        candidates: list[tuple[str, float, str]] = []
        for candidate in Path("runs/profiles").glob(f"{facts.repo_name}-*.json"):
            try:
                content = candidate.read_text(encoding="utf-8")
                stored_range = json.loads(content).get("range", "")
            except (ValueError, AttributeError):
                continue
            candidates.append(
                (stored_range, candidate.stat().st_mtime, content)
            )
        previous_profile = select_previous_profile(candidates, range_spec)
        if previous_profile:
            log.log("compose: previous profile loaded "
                    f"(newest stored profile for another range)")
        with Agent(
            name="coordinator",
            instructions=COORDINATOR_INSTRUCTIONS,
            tools=[],
            session_id=session_id,
            model=model,
        ) as composer:
            reviews_json = json.dumps(
                [r.model_dump() for r in reviews], indent=1
            )
            delta_instruction = (
                "This is the first ChangeWatch run for this repository: "
                "leave delta_since_last_run empty."
                if not previous_profile
                else "The previous ChangeWatch profile for this repository "
                f"is:\n{previous_profile}\nSet delta_since_last_run to a "
                "short paragraph on what is different this time (new risk "
                "areas, resolved concerns, risk trend)."
            )
            intro_example = (
                '{"headline": "<one sentence>", "overall_risk": "low", '
                '"delta_since_last_run": "", "recommendations": []}'
            )
            compose_prompt = (
                f"ChangeWatch run for {facts.repo_name} {range_spec}. "
                f"Reviewer results:\n{reviews_json}\n\n"
                f"{delta_instruction}\n\n"
                "Reply with ONLY the JSON object, no other text, exactly "
                f"in this shape:\n{intro_example}"
            )
            intro: ReportIntro | None = None
            intro_fallback = False
            try:
                intro = run_structured(
                    composer,
                    compose_prompt,
                    ReportIntro,
                    example_json=intro_example,
                    label="compose",
                    log=log,
                    attempts=3,
                    timeout_seconds=RUN_TIMEOUT_SECONDS,
                )
            except (ProviderError, TurnTimeoutError, ValueError) as exc:
                log.error("compose", exc)
            except ValidationError as exc:
                log.error("compose", exc)
            if intro is None:
                # Deterministic fallback (logged + noted in the report
                # header): the intro is assembled from the validated
                # reviews only, never invented. The pipeline must not die
                # on the intro when the reviews themselves are sound.
                intro = _fallback_intro(
                    facts.repo_name, range_spec, reviews, previous_profile
                )
                intro_fallback = True
                log.log(
                    "compose: model attempts failed; using deterministic "
                    "fallback intro assembled from validated reviews"
                )
            if previous_profile:
                # The cross-run delta is derived, not narrated: the
                # composer wrote a wrong delta 2 times in 3 runs (run 2b
                # contradicted its own change set; run 2c said nothing
                # about the change), so the stored profile + git facts
                # decide it (FINDINGS.md F10). Same for an echoed
                # headline (run 2b's was the run-1 src review verbatim).
                intro.delta_since_last_run = deterministic_delta(
                    previous_profile, reviews, facts
                )
                log.log("compose: delta computed deterministically from "
                        "stored profile + git facts")
                if headline_is_echo(intro.headline, previous_profile):
                    overall = "low"
                    for review in reviews:
                        if _RISK_ORDER.get(review.risk_level, 0) > _RISK_ORDER[overall]:
                            overall = review.risk_level
                    intro.headline = (
                        f"{facts.repo_name} {range_spec}: "
                        f"{len(reviews)} cluster(s) reviewed, "
                        f"highest risk {overall}"
                    )
                    log.log("compose: headline echoed the previous run; "
                            "replaced with the deterministic headline")
        log.stage_seconds["compose"] = time.time() - t0
        profile_path.parent.mkdir(parents=True, exist_ok=True)
        profile_path.write_text(
            json.dumps(
                {
                    "repo_name": facts.repo_name,
                    "range": range_spec,
                    "headline": intro.headline,
                    "overall_risk": intro.overall_risk,
                    "clusters": [
                        {"cluster": r.cluster, "risk_level": r.risk_level,
                         "summary": r.summary}
                        for r in reviews
                    ],
                },
                indent=1,
            ),
            encoding="utf-8",
        )
        log.log(f"compose: profile saved to {profile_path}")
        log.log(
            f"compose: risk={intro.overall_risk} headline={intro.headline[:120]} "
            f"delta={'yes' if intro.delta_since_last_run else 'no'}"
        )

        report = ChangeWatchReport(
            repo_name=facts.repo_name,
            range=range_spec,
            headline=intro.headline,
            overall_risk=intro.overall_risk,
            delta_since_last_run=intro.delta_since_last_run,
            cluster_reviews=reviews,
            recommendations=intro.recommendations,
        )
        if intro_fallback:
            header.append(
                "intro: deterministic fallback assembled from validated "
                "reviews (composer model attempts failed; see run log)"
            )
        header.append(f"stage seconds: {json.dumps(log.stage_seconds)}")
        header.append(f"typed errors: {log.errors or 'none'}")
        markdown = render_report(report, facts, header, review_failures)
        summary["report"] = report.model_dump()
        summary["markdown_sha256"] = hashlib.sha256(
            markdown.encode("utf-8")
        ).hexdigest()

        # -- stage 4: gated publish via handoff -------------------------------
        # The report content is staged for the publisher's no-arg tool
        # (see publish.py): the delegator hands off a short instruction
        # and never carries the report text through model tokens — run 1b
        # showed the 1.5B model failing that copy 1 time in 2 (F9). The
        # approved attempt is retried: a flaky handoff must not lose a
        # run whose report is already composed. Run 2 showed a harder
        # failure mode (all 4 attempts refused by the freshness guard,
        # forced_tools never firing), so after the retries the pipeline
        # falls back to a deterministic write of the staged report —
        # only when an approved attempt was made, so the gate still
        # applies. The delegator gets a fresh session: the pipeline
        # session's pricing transcript trips the freshness guard.
        stage_output_path(out_path)
        stage_report_content(markdown)
        if demo_gate:
            attempts = [False, True, True, True]
        elif approve_writes:
            attempts = [True, True, True]
        else:
            attempts = [False]
        for allow in attempts:
            t0 = time.time()
            result = None
            try:
                with Agent(
                    name="coordinator",
                    instructions=COORDINATOR_INSTRUCTIONS,
                    tools=[],
                    handoffs=[Handoff(target=publisher)],
                    forced_tools=[TRANSFER_TOOL],
                    session_id=publish_session_id(session_id),
                    model=model,
                ) as delegator:
                    result = delegator.run(
                        "Publish the completed ChangeWatch report for "
                        f"{facts.repo_name} {range_spec}. Hand off to the "
                        "publisher.",
                        approval_callback=_approval_callback(allow, log),
                        timeout_seconds=RUN_TIMEOUT_SECONDS,
                    )
            except (ProviderError, TurnTimeoutError) as exc:
                # A provider failure in the delegator turn is the same
                # class as a refused handoff: the attempt produced no
                # file, so log it and move on to the next attempt / the
                # deterministic fallback instead of crashing a run whose
                # report is already composed (the live smoke test hit
                # this when F2 poisoned every provider call).
                log.error("publish", exc)
                result = None
            log.stage_seconds[f"publish(allow={allow})"] = time.time() - t0
            if result is None:
                log.log("publish: no file written (provider error in "
                        "delegator turn)")
            else:
                kind = result.metadata.get("respond_kind")
                log.log(
                    f"publish(allow={allow}): respond_kind={kind} "
                    f"text={result.text.strip()[:200]}"
                )
            written = Path(out_path)
            if file_matches_markdown(str(written), markdown):
                disk = written.read_text(encoding="utf-8")
                summary["published"] = True
                summary["published_via"] = "handoff"
                summary["published_exact_match"] = True
                log.log(
                    f"publish: file present, exact_match=True "
                    f"chars={len(disk)}"
                )
                break
            if written.exists():
                # A stale report from an earlier run is still on disk
                # (run 2c mistook it for this run's publish and skipped
                # every approved attempt). It is not this run's file:
                # keep going so an approved attempt or the fallback can
                # overwrite it.
                log.log("publish: stale file present (sha mismatch), ignoring")
            log.log("publish: no file written (handoff denied or paused)")
        if fallback_allowed(summary["published"], any(attempts)):
            # The handoff was approved but the model refused every attempt
            # (run 2: freshness-guard refusals on all 4 attempts). Write
            # the already-rendered, already-hashed markdown directly —
            # byte-identical to what the publisher's tool would have
            # written. The approval gate is preserved: this branch can
            # only run after an approved attempt.
            result = write_staged_report()
            log.log(f"publish: deterministic fallback: {result}")
            written = Path(out_path)
            if written.exists():
                disk = written.read_text(encoding="utf-8")
                summary["published"] = True
                summary["published_via"] = "deterministic-fallback"
                summary["published_exact_match"] = disk == markdown
                log.log(
                    "publish: fallback file present, "
                    f"exact_match={disk == markdown} chars={len(disk)}"
                )

    summary["seconds"] = round(time.time() - started, 1)
    summary["errors"] = log.errors
    log.log(f"done in {summary['seconds']}s published={summary['published']}")
    log.flush()
    return summary
