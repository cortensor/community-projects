"""The product workflow: fetch → decide → record → report.

Design rule: the model proposes, this layer verifies. After every turn the
workflow reconciles the store with the batch, retries missing issues once with a
narrower prompt, and only then records an explicit deterministic fallback. A run
can therefore never silently drop an issue, and the report always says which
decisions came from the model.
"""

from __future__ import annotations

import json
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4

from openminion import AgentOutputValidationError, ProviderError, TurnTimeoutError

from .agents import (
    duplicate_auditor,
    load_runtime,
    release_agent,
    triage_agent,
)
from .github import GitHubClient, load_snapshot
from .models import (
    DuplicateVerdict,
    ReleaseNote,
    ReleaseNotes,
    IssueSnapshot,
    RunRecord,
    StoredDecision,
    TriageDecision,
    TriageSummary,
    utc_now,
)
from .prompts import APPLY_INSTRUCTIONS, RELEASE_PLAN_PROMPT, retry_prompt, triage_prompt
from .proposals import ApprovalGate
from .report import render_status, render_triage_report, write_run_artifacts
from .signals import IssueIndex
from .store import Store
from .tools import (
    ReleaseContext,
    TriageContext,
    build_release_tools,
    build_triage_tools,
    format_pull_brief,
)

Approve = Callable[[str, dict[str, Any], str], bool]
RATE_LIMIT_SLEEP_SECONDS = 65


@dataclass
class TriageOutcome:
    run: RunRecord
    decisions: list[StoredDecision]
    markdown: str
    markdown_path: Path | None = None
    json_path: Path | None = None
    session_id: str = ""
    fallback_used: list[int] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass
class ReleaseOutcome:
    run: RunRecord
    markdown: str
    path: Path | None = None




class RadarWorkflow:
    def __init__(
        self,
        *,
        config_path: str,
        repo: str,
        store: Store,
        client: GitHubClient,
        out_dir: Path,
        model_label: str = "",
        session_mode: str = "repo",
        allow_apply: bool = False,
        turn_timeout_seconds: int = 900,
        batch_size: int = 2,
        approval: Approve | None = None,
        echo: Callable[[str], None] = print,
    ) -> None:
        self.config_path = config_path
        self.repo = repo
        self.store = store
        self.client = client
        self.out_dir = out_dir
        self.model_label = model_label
        self.session_mode = session_mode
        self.allow_apply = allow_apply
        self.turn_timeout_seconds = turn_timeout_seconds
        self.batch_size = batch_size
        self.approval = approval
        self.gate = ApprovalGate(store=store, operator=approval, echo=echo)
        self.echo = echo

    # -- helpers -------------------------------------------------------
    def _session_id(self, kind: str) -> str:
        if self.session_mode == "fresh":
            return f"issue-radar-{kind}-{uuid4().hex[:10]}"
        slug = self.repo.replace("/", "-").lower()
        return f"issue-radar:{slug}:{kind}"

    def _approval_callback(self, name: str, payload: dict[str, Any], reason: str) -> bool:
        """OpenMinion's approval_callback for a gated write tool.

        ``reason`` is the approval id the runtime generated. The gate records the
        allow-once/deny answer and marks a denied proposal; returning False makes
        OpenMinion answer DENY so the tool handler never runs.
        """

        return self.gate(name, payload, reason)

    def _record_stats(self, run: RunRecord, result: Any) -> None:
        stats = getattr(result, "stats", {}) or {}
        run.calls = int(stats.get("llm_calls", 0) or 0)
        run.tool_calls = int(stats.get("tool_calls", 0) or 0)
        run.input_tokens = int(stats.get("input_tokens", 0) or 0)
        run.output_tokens = int(stats.get("output_tokens", 0) or 0)
        run.duration_ms = int(stats.get("duration_ms", 0) or 0)

    def _accumulate_stats(self, run: RunRecord, result: Any) -> None:
        stats = getattr(result, "stats", {}) or {}
        run.calls += int(stats.get("llm_calls", 0) or 0)
        run.tool_calls += int(stats.get("tool_calls", 0) or 0)
        run.input_tokens += int(stats.get("input_tokens", 0) or 0)
        run.output_tokens += int(stats.get("output_tokens", 0) or 0)
        run.duration_ms += int(stats.get("duration_ms", 0) or 0)

    # -- triage --------------------------------------------------------
    def triage(
        self,
        *,
        limit: int = 8,
        snapshot_path: Path | None = None,
    ) -> TriageOutcome:
        run = RunRecord(
            run_id=uuid4().hex[:12],
            repo=self.repo,
            kind="triage",
            started_at=utc_now(),
            model=self.model_label,
        )
        self.store.start_run(run)
        notes: list[str] = []

        issues, pulls = self._load_issues(snapshot_path, limit=limit)
        self.store.upsert_issues(issues)
        pending = self.store.pending(self.repo, issues)
        run.skipped = len(issues) - len(pending)

        if not pending:
            run.status = "noop"
            run.finished_at = utc_now()
            self.store.finish_run(run)
            decisions = [
                row for number, row in self.store.decisions_for(self.repo).items()
                if number in {issue.number for issue in issues}
            ]
            markdown = render_triage_report(
                repo=self.repo,
                run=run,
                decisions=sorted(decisions, key=lambda row: row.number),
                pending_before=0,
                review_queue=[],
                proposals=self.store.proposals_for(self.repo),
                approvals=self.store.approvals(),
            )
            markdown = (
                markdown
                + "\n> Every issue in this snapshot already has a decision for its current "
                "revision. This run made no model calls.\n"
            )
            md_path, json_path = write_run_artifacts(self.out_dir, run, markdown, decisions)
            return TriageOutcome(run, decisions, markdown, md_path, json_path)

        index = IssueIndex(issues)
        run.session_id = self._session_id("triage")
        batch_size = max(1, min(self.batch_size, len(pending)))
        batches = [
            pending[index : index + batch_size]
            for index in range(0, len(pending), batch_size)
        ]
        review_queue: list[dict[str, str]] = []
        label_plan_rows: list[dict[str, str]] = []
        tool_events: list[dict[str, Any]] = []

        runtime = load_runtime(self.config_path)
        fallback_used: list[int] = []
        for batch_index, batch in enumerate(batches):
            try:
                numbers = [issue.number for issue in batch]
                session_id = (
                    run.session_id
                    if batch_index == 0
                    else f"issue-radar-b{batch_index}-{run.run_id}"
                )
                ctx = TriageContext(
                    repo=self.repo,
                    issues={issue.number: issue for issue in issues},
                    index=index,
                    store=self.store,
                    run_id=run.run_id,
                    pending_numbers=numbers,
                    allow_apply=self.allow_apply,
                    out_dir=self.out_dir,
                )
                tools = build_triage_tools(ctx, include_apply=self.allow_apply)
                self.echo(
                    f"[issue-radar] batch {batch_index + 1}/{len(batches)}: "
                    f"triaging {len(numbers)} issue(s) in session {session_id}"
                )
                with triage_agent(
                    runtime,
                    tools=tools,
                    session_id=session_id,
                    extra_instructions=APPLY_INSTRUCTIONS if self.allow_apply else "",
                ) as agent:
                    briefs = "\n\n".join(ctx.brief(number) for number in numbers)
                    prompt = triage_prompt(self.repo, numbers, briefs)
                    result = self._run_with_retry(agent, prompt, run=run)
                    self._accumulate_stats(run, result)
                    summary = self._summary_from(result, notes)
                    missing = [
                        number for number in numbers
                        if not self.store.is_current(
                            next(issue for issue in batch if issue.number == number)
                        )
                    ]
                    if missing:
                        self.echo(f"[issue-radar] {len(missing)} issue(s) missing, one retry")
                        retry_briefs = "\n\n".join(ctx.brief(number) for number in missing)
                        retry = self._run_with_retry(
                            agent,
                            retry_prompt(missing, retry_briefs),
                            run=run,
                            accumulate=True,
                        )
                        self._accumulate_stats(run, retry)
                    if summary is not None and summary.notes:
                        notes.append(summary.notes)
                review_queue.extend(ctx.review_queue)
                label_plan_rows.extend(ctx.applied)
                tool_events.extend(ctx.tool_events)
            except (ProviderError, TurnTimeoutError, AgentOutputValidationError) as exc:
                batch_decided = all(
                    self.store.is_current(issue) for issue in batch
                )
                if batch_decided:
                    notes.append(
                        f"batch {batch_index + 1}: post-turn self-check skipped "
                        f"({self._describe_failure(exc)}); all decisions were already stored"
                    )
                else:
                    notes.append(f"batch {batch_index + 1}: " + self._describe_failure(exc))
                self.echo(f"[issue-radar] batch {batch_index + 1} degraded: {exc}")
            except Exception as exc:  # keep the run record honest
                notes.append(f"batch {batch_index + 1} unexpected error: {type(exc).__name__}: {exc}")
                self.echo(traceback.format_exc(limit=3))
        runtime.close()

        # deterministic completion: never leave a pending issue undecided
        for issue in pending:
            if self.store.is_current(issue):
                continue
            fallback = fallback_decision(issue)
            self.store.record_decision(
                issue, fallback, run_id=run.run_id, source="fallback"
            )
            fallback_used.append(issue.number)

        decisions = [
            self.store.latest_decision(self.repo, issue.number) for issue in pending
        ]
        decisions = [row for row in decisions if row is not None]
        run.triaged = len(decisions)
        run.status = "completed" if not fallback_used else "completed-with-fallback"
        run.finished_at = utc_now()
        self.store.finish_run(run)

        label_plan = label_plan_rows if self.allow_apply else None
        proposals = self.store.proposals_for(self.repo)
        approvals = self.store.approvals()
        markdown = render_triage_report(
            repo=self.repo,
            run=run,
            decisions=decisions,
            pending_before=len(pending),
            review_queue=review_queue,
            label_plan=label_plan,
            proposals=proposals,
            approvals=approvals,
        )
        if fallback_used:
            markdown += (
                "\n> Deterministic fallback was used for "
                + ", ".join(f"#{n}" for n in fallback_used)
                + " (the model returned no decision).\n"
            )
        if notes:
            markdown += "\n## Run notes\n" + "\n".join(f"- {note}" for note in notes) + "\n"
        md_path, json_path = write_run_artifacts(
            self.out_dir,
            run,
            markdown,
            decisions,
            extra={
                "review_queue": review_queue,
                "tool_events": tool_events,
                "label_plan": label_plan,
                "proposals": [item.model_dump() for item in proposals],
                "approvals": [item.model_dump() for item in approvals],
            },
        )
        return TriageOutcome(
            run,
            decisions,
            markdown,
            md_path,
            json_path,
            session_id,
            fallback_used,
            notes,
        )

    def _load_issues(
        self, snapshot_path: Path | None, *, limit: int
    ) -> tuple[list[IssueSnapshot], list[dict[str, Any]]]:
        if snapshot_path is not None:
            issues, pulls = load_snapshot(snapshot_path)
            return issues[:limit], pulls
        issues = self.client.open_issues(self.repo, limit=limit)
        return issues, self.client.merged_pulls(self.repo, limit=10)

    def _run_with_retry(
        self, agent: Any, prompt: str, *, run: RunRecord, accumulate: bool = False
    ) -> Any:
        try:
            return agent.run(
                prompt,
                timeout_seconds=self.turn_timeout_seconds,
                approval_callback=self._approval_callback,
            )
        except ProviderError as exc:
            text = str(exc)
            rate_limited = any(token in text for token in ("402", "429", "rate limit", "Free limit"))
            if not rate_limited:
                raise
            self.echo(
                f"[issue-radar] provider rate limit hit; waiting {RATE_LIMIT_SLEEP_SECONDS}s "
                "and retrying once"
            )
            time.sleep(RATE_LIMIT_SLEEP_SECONDS)
            return agent.run(
                prompt,
                timeout_seconds=self.turn_timeout_seconds,
                approval_callback=self._approval_callback,
            )

    @staticmethod
    def _summary_from(result: Any, notes: list[str]) -> TriageSummary | None:  # noqa: ARG004
        output = getattr(result, "output", None)
        if isinstance(output, TriageSummary):
            return output
        return None

    @staticmethod
    def _describe_failure(exc: Exception) -> str:
        if isinstance(exc, ProviderError):
            text = str(exc)
            if "16,000 characters" in text or "413" in text:
                return "provider context limit reached"
            if "402" in text or "429" in text or "Free limit" in text:
                return "provider rate limit reached"
            return f"provider failure: {exc.code}".strip()
        if isinstance(exc, TurnTimeoutError):
            return "turn timed out; completed from recorded decisions and fallback"
        if isinstance(exc, AgentOutputValidationError):
            return "final summary failed schema validation; decisions were kept"
        return str(exc)

    # -- duplicate audit (delegation) ---------------------------------
    def audit_duplicate(self, left: int, right: int, *, snapshot_path: Path | None = None) -> DuplicateVerdict:
        issues, _ = self._load_issues(snapshot_path, limit=50)
        by_number = {issue.number: issue for issue in issues}
        for number in (left, right):
            if number not in by_number:
                raise ValueError(f"issue #{number} is not in the snapshot")
        runtime = load_runtime(self.config_path)
        try:
            return duplicate_auditor(
                runtime,
                left_text=f"#{left} {by_number[left].title}\n{by_number[left].body[:1200]}",
                right_text=f"#{right} {by_number[right].title}\n{by_number[right].body[:1200]}",
                timeout_seconds=self.turn_timeout_seconds,
            )
        finally:
            runtime.close()

    # -- release notes -------------------------------------------------
    def release_notes(
        self,
        *,
        version: str = "next",
        snapshot_path: Path | None = None,
    ) -> ReleaseOutcome:
        run = RunRecord(
            run_id=uuid4().hex[:12],
            repo=self.repo,
            kind="release-notes",
            started_at=utc_now(),
            model=self.model_label,
        )
        self.store.start_run(run)
        issues, pulls = self._load_issues(snapshot_path, limit=30)
        session_id = self._session_id("release")
        run.session_id = session_id
        ctx = ReleaseContext(self.repo, pulls, run.run_id)
        runtime = load_runtime(self.config_path)
        try:
            with release_agent(
                runtime, tools=build_release_tools(ctx), session_id=session_id
            ) as agent:
                briefs = "\n".join(format_pull_brief(pull) for pull in pulls[:6])
                prompt = RELEASE_PLAN_PROMPT.format(
                    repo=self.repo, count=min(len(pulls), 6), version=version, pulls=briefs
                )
                result = self._run_with_retry(agent, prompt, run=run)
                self._record_stats(run, result)
                notes = ctx.submitted
                if notes is None:
                    notes = fallback_release_notes(version, pulls)
                    run.status = "completed-with-fallback"
        except (ProviderError, TurnTimeoutError, AgentOutputValidationError) as exc:
            if ctx.submitted is None:
                run.status = "failed"
                run.finished_at = utc_now()
                self.store.finish_run(run)
                raise RuntimeError(self._describe_failure(exc)) from exc
            # The notes were stored by the tool; only the post-turn self-check failed.
            notes = ctx.submitted
            run.error = self._describe_failure(exc)
        finally:
            runtime.close()

        markdown = render_release_notes(self.repo, version, notes)
        path = self.out_dir / f"release-notes-{version.replace('/', '-')}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(markdown, encoding="utf-8")
        self.store.save_release_notes(self.repo, version, markdown, run.run_id)
        run.status = "completed"
        run.finished_at = utc_now()
        self.store.finish_run(run)
        return ReleaseOutcome(run, markdown, path)

    # -- status --------------------------------------------------------
    def status(self) -> str:
        return render_status(self.store, self.repo)


def render_release_notes(repo: str, version: str, notes: Any) -> str:
    lines = [f"# {repo} — {version}", ""]
    highlights = list(getattr(notes, "highlights", []) or [])
    if highlights:
        lines.append("## Highlights")
        lines.extend(f"- {item}" for item in highlights)
        lines.append("")
    grouped: dict[str, list[str]] = {}
    for note in getattr(notes, "notes", []) or []:
        grouped.setdefault(note.category, []).append(note.headline)
    titles = {
        "feature": "Added",
        "fix": "Fixed",
        "docs": "Docs",
        "breaking": "Breaking",
        "chore": "Internal",
    }
    for key in ("breaking", "feature", "fix", "docs", "chore"):
        if grouped.get(key):
            lines.append(f"## {titles[key]}")
            lines.extend(f"- {item}" for item in grouped[key])
            lines.append("")
    if len(lines) <= 2:
        lines.append("_The model returned no notes._")
    return "\n".join(lines).strip() + "\n"


def fallback_release_notes(version: str, pulls: list[dict[str, Any]]) -> ReleaseNotes:
    """Deterministic notes from PR titles when the model returns nothing."""

    notes: list[ReleaseNote] = []
    for pull in pulls:
        title = str(pull.get("title") or "").strip()
        if not title:
            continue
        lowered = title.lower()
        category = "chore"
        if lowered.startswith(("feat", "add", "new")):
            category = "feature"
        elif lowered.startswith(("fix", "bug")):
            category = "fix"
        elif lowered.startswith("docs"):
            category = "docs"
        elif "breaking" in lowered:
            category = "breaking"
        notes.append(
            ReleaseNote(
                headline=f"{title} (#{pull.get('number')})",
                body=title,
                category=category,  # type: ignore[arg-type]
                pr_number=pull.get("number"),
            )
        )
    return ReleaseNotes(version=version, highlights=[], notes=notes)


def fallback_decision(issue: IssueSnapshot) -> TriageDecision:
    """A transparent, deterministic last resort when the model returns nothing."""

    text = f"{issue.title} {issue.body}".lower()
    if any(word in text for word in ("crash", "traceback", "error", "bug", "broken", "fail")):
        category = "bug"
    elif any(word in text for word in ("docs", "readme", "typo", "documentation")):
        category = "docs"
    elif issue.title.strip().endswith("?") or text.startswith(("how ", "why ")):
        category = "question"
    elif any(word in text for word in ("add", "support", "feature", "request", "allow")):
        category = "feature"
    else:
        category = "chore"
    severity = "P2" if category == "bug" and "crash" in text else "P3"
    return TriageDecision(
        number=issue.number,
        category=category,  # type: ignore[arg-type]
        severity=severity,  # type: ignore[arg-type]
        area="other",
        duplicate_of=None,
        confidence=0.15,
        rationale=(
            "Deterministic fallback used because no model decision was recorded for this "
            "issue revision; treat as a placeholder and re-run triage."
        ),
        suggested_reply=(
            "Thanks for the report — a maintainer will take a look. If you can share the "
            "version, environment, and exact steps, that would help us reproduce it."
        ),
        needs_info=True,
    )
