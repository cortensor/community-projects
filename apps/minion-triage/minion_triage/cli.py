"""Command line entry point for Triage Minion."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from . import github, render
from .schema import TriageReport as _TriageReport
from .schema import TriageReport
from .state import TriageState
from .tools import ToolContext, build_tools

KST = timezone(timedelta(hours=9))
PROJECT_ROOT = Path(__file__).resolve().parent.parent

TRIAGE_INSTRUCTIONS = """Triage GitHub issues for {repo}.
1) Call fetch_new_issues(limit={limit}).
2) Return the structured report for the issues it returned. Never invent a fact.
critical = data loss or broken core path, low = polish. needs_info = no reproduction.
one_line <= 120 chars. Call propose_label_change at most once per issue, and only
for critical/high issues that are clearly bugs."""

INLINE_INSTRUCTIONS = """Triage GitHub issues for {repo}. Return ONLY one JSON object, no prose, with:
{{"summary": "two sentences", "top_priority": <issue number>,
 "issues": [{{"number": <int>, "kind": "bug|feature|docs|question|chore",
  "area": "<subsystem>", "severity": "critical|high|medium|low",
  "duplicate_of": <int or null>, "needs_info": <bool>,
  "suggested_labels": ["<label>"], "one_line": "<<=120 chars>",
  "next_action": "<one step>"}}]}}
critical = data loss or a broken core path, low = polish. needs_info when the report
has no reproduction. triage every issue you are given, invent nothing."""

REPORT_PREFIX = re.compile(r"^[A-Za-z0-9_.-]{1,40}:\s*")

FOLLOWUP_INSTRUCTIONS = """You are continuing a triage session for {repo}.
Earlier in this session you triaged recent issues. Draft a short maintainer reply
for the requested issue: acknowledge the report, name what you would need to
reproduce it, and give one concrete next step. Plain markdown, at most 90 words.
Do not promise a fix or a date."""


def _now() -> datetime:
    return datetime.now(KST)


def _paths(root: Path) -> dict[str, Path]:
    return {
        "root": root,
        "reports": root / "reports",
        "state": root / "state" / "seen.json",
    }


def _approval_callback(mode: str, log: list[str]):
    """Operator policy: refusals and allowances are written to the run log."""

    def decide(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        if tool_name != "propose_label_change":
            log.append(f"policy: auto-deny unexpected confirmation for {tool_name}")
            return False
        if mode == "allow":
            log.append(f"policy: operator allowed {tool_name} ({approval_id})")
            return True
        if mode == "ask" and sys.stdin.isatty():
            answer = input(
                f"Approve label change #{args.get('number')} -> {args.get('labels')}? [y/N] "
            )
            allowed = answer.strip().lower() in {"y", "yes"}
            log.append(f"policy: operator {'allowed' if allowed else 'denied'} {tool_name}")
            return allowed
        log.append(f"policy: non-interactive run denied {tool_name} ({approval_id})")
        return False

    return decide


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _resolve_root(args: argparse.Namespace) -> Path:
    return Path(args.root).expanduser().resolve() if args.root else PROJECT_ROOT


def _agent_config(args: argparse.Namespace) -> str | None:
    if args.config:
        return str(Path(args.config).expanduser())
    env = os.environ.get("OPENMINION_CONFIG", "").strip()
    return env or None


def run_triage(args: argparse.Namespace) -> int:
    paths = _paths(_resolve_root(args))
    state = TriageState(paths["state"])
    started = _now()

    notes: list[str] = []
    if args.replay:
        report = json.loads(Path(args.replay).read_text(encoding="utf-8"))
        source = f"replay:{args.replay}"
    elif args.mode == "inline":
        report, source, notes = _run_inline(args, state)
    else:
        from openminion import Agent, ProviderError, TurnTimeoutError

        ctx = ToolContext(repo=args.repo, state=state, apply_labels=args.apply)
        log: list[str] = []
        approval_log: list[str] = []

        agent_kwargs: dict[str, Any] = {
            "agent_id": args.agent,
            "instructions": TRIAGE_INSTRUCTIONS.format(repo=args.repo, limit=args.limit),
            "tools": build_tools(ctx),
            "output_type": TriageReport,
            "session_id": args.session,
        }
        config_path = _agent_config(args)
        if config_path:
            agent_kwargs["config_path"] = config_path
        try:
            with Agent(**agent_kwargs) as agent:
                prior = state.summary_for_model()
                result = agent.run(
                    f"Triage the newest {args.limit} untriaged open issues in {args.repo}. "
                    f"Earlier-run context: {prior}",
                    timeout_seconds=args.timeout,
                    approval_callback=_approval_callback(args.approve_labels, approval_log),
                )
        except (ProviderError, TurnTimeoutError) as exc:
            print(f"model provider failed: {exc}", file=sys.stderr)
            return 2
        report = result.output.model_dump()
        source = f"session:{result.session_id}"
        print(f"[agent] tool calls: {[name for name, _ in ctx.calls] or 'none'}")
        if approval_log:
            for line in approval_log:
                print(f"[{line}]")
        print(f"[agent] session={result.session_id} run={result.run_id}")

    stamp = started.strftime("%Y-%m-%d %H:%M KST")
    slug = started.strftime("%Y-%m-%d-%H%M")
    markdown = render.render_report(report, repo=args.repo, generated_at=stamp)
    report_path = paths["reports"] / f"triage-{slug}.md"
    json_path = paths["reports"] / f"triage-{slug}.json"
    _write_text(report_path, markdown)
    _write_text(json_path, json.dumps({"generated_at": stamp, "repo": args.repo, "source": source, "report": report}, ensure_ascii=False, indent=1))
    state.record(report, repo=args.repo)

    for note in notes:
        print(f"[agent] {note}")
    print(markdown)
    print(f"[minion-triage] wrote {report_path}")
    print(f"[minion-triage] wrote {json_path}")
    return 0


KIND_SYNONYMS = {
    "documentation": "docs", "doc": "docs", "enhancement": "feature", "feat": "feature",
    "improvement": "feature", "issue": "bug", "defect": "bug", "fix": "bug",
    "task": "chore", "maintenance": "chore", "refactor": "chore", "support": "question",
}
SEVERITY_SYNONYMS = {
    "blocker": "critical", "urgent": "critical", "major": "high", "minor": "low",
    "trivial": "low", "normal": "medium", "moderate": "medium",
}


def _json_candidates(text: str) -> list[dict]:
    """Return every balanced JSON object found in a model reply, in order."""

    decoder = json.JSONDecoder()
    found: list[dict] = []
    for index, char in enumerate(text):
        if char != "{":
            continue
        try:
            value, _ = decoder.raw_decode(text[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            found.append(value)
    return found


def _normalize_issue(item: dict) -> dict:
    item = dict(item)
    kind = str(item.get("kind") or "bug").strip().lower()
    item["kind"] = KIND_SYNONYMS.get(kind, kind)
    severity = str(item.get("severity") or "medium").strip().lower()
    item["severity"] = SEVERITY_SYNONYMS.get(severity, severity)
    item.setdefault("area", "unknown")
    item.setdefault("duplicate_of", None)
    item.setdefault("needs_info", False)
    labels = item.get("suggested_labels") or []
    item["suggested_labels"] = [str(label) for label in labels][:3]
    item.setdefault("one_line", "")
    item.setdefault("next_action", "Review the report")
    item["number"] = int(item.get("number") or 0)
    return item


def _parse_report_text(text: str) -> dict:
    """Pull the triage JSON out of a model reply that may carry a name prefix or fences."""

    cleaned = REPORT_PREFIX.sub("", text.strip())
    errors: list[str] = []
    for candidate in _json_candidates(cleaned):
        if "issues" not in candidate:
            continue
        candidate["issues"] = [_normalize_issue(item) for item in candidate.get("issues") or []]
        candidate.setdefault("summary", "")
        issues = candidate["issues"]
        if not candidate.get("top_priority") and issues:
            candidate["top_priority"] = issues[0]["number"]
        try:
            return _TriageReport.model_validate(candidate).model_dump()
        except Exception as exc:  # noqa: BLE001
            errors.append(str(exc).splitlines()[0])
    raise ValueError(
        "model reply did not contain a valid triage report "
        f"({len(errors)} candidate(s) rejected): {text[:300]!r}"
    )


def _run_inline(args: argparse.Namespace, state: TriageState) -> tuple[dict, str, list[str]]:
    """One model-backed turn without SDK tools: the app fetches, the model classifies.

    This keeps a run to four provider calls, which is what a rate-limited free
    gateway can finish inside a demo; see docs/BUILDING_BLOCKS.md F-01.
    """

    from openminion import Agent, ProviderError, TurnTimeoutError

    issues = github.list_open_issues(args.repo, limit=args.limit, skip=state.seen_numbers)
    if not issues:
        raise SystemExit("no untriaged open issues left for this repository")
    agent_kwargs: dict[str, Any] = {
        "agent_id": args.agent,
        "instructions": INLINE_INSTRUCTIONS.format(repo=args.repo),
        "tools": [],
        "session_id": args.session,
    }
    config_path = _agent_config(args)
    if config_path:
        agent_kwargs["config_path"] = config_path
    prompt = (
        f"Earlier-run context: {state.summary_for_model()}\n"
        f"Issues to triage ({len(issues)}):\n{json.dumps(issues, ensure_ascii=False)}"
    )
    try:
        with Agent(**agent_kwargs) as agent:
            result = agent.run(prompt, timeout_seconds=args.timeout)
    except (ProviderError, TurnTimeoutError) as exc:
        print(f"model provider failed: {exc}", file=sys.stderr)
        raise SystemExit(2)
    try:
        report = _parse_report_text(result.text)
    except ValueError as exc:
        dump = Path(args.root or ".") / "runs" / f"raw-reply-{_now().strftime('%Y-%m-%d-%H%M')}.txt"
        dump.parent.mkdir(parents=True, exist_ok=True)
        dump.write_text(result.text, encoding="utf-8")
        raise SystemExit(f"{exc}\nraw reply saved to {dump}")
    return report, f"session:{result.session_id}", [f"inline model turn ({result.stats.get('llm_calls')} llm calls)"]


def run_followup(args: argparse.Namespace) -> int:
    from openminion import Agent, ProviderError, TurnTimeoutError

    paths = _paths(_resolve_root(args))
    issue = github.fetch_issue(args.repo, args.issue)
    agent_kwargs: dict[str, Any] = {
        "agent_id": args.agent,
        "instructions": FOLLOWUP_INSTRUCTIONS.format(repo=args.repo),
        "tools": [],
        "session_id": args.session,
    }
    config_path = _agent_config(args)
    if config_path:
        agent_kwargs["config_path"] = config_path
    prompt = (
        f"Issue #{issue['number']} — {issue['title']}\n\n{issue['body'][:1500]}\n\n"
        "Write the maintainer reply."
    )
    try:
        with Agent(**agent_kwargs) as agent:
            result = agent.run(prompt, timeout_seconds=args.timeout)
    except (ProviderError, TurnTimeoutError) as exc:
        print(f"model provider failed: {exc}", file=sys.stderr)
        return 2
    draft_path = paths["reports"] / f"reply-{args.issue}-{_now().strftime('%Y-%m-%d-%H%M')}.md"
    _write_text(draft_path, render.render_followup(args.issue, result.text))
    print(result.text)
    print(f"[minion-triage] wrote {draft_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="minion-triage", description=__doc__)
    parser.add_argument("--root", default=None, help="Project root for reports/ and state/")
    parser.add_argument("--config", default=None, help="OpenMinion agents.json to use")
    parser.add_argument("--agent", default="openminion", help="Configured OpenMinion agent id")
    parser.add_argument("--session", default="minion-triage-demo", help="OpenMinion session id")
    parser.add_argument("--timeout", type=float, default=600.0, help="Turn deadline in seconds")
    sub = parser.add_subparsers(dest="command", required=True)

    triage = sub.add_parser("triage", help="Triage the newest untriaged issues")
    triage.add_argument("--repo", default="openminion/openminion")
    triage.add_argument("--limit", type=int, default=5)
    triage.add_argument(
        "--approve-labels",
        choices=["ask", "allow", "deny"],
        default="ask",
        help="How the operator answers the label-change confirmation",
    )
    triage.add_argument(
        "--apply",
        action="store_true",
        help="Really POST labels (needs GITHUB_TOKEN); default is a dry run",
    )
    triage.add_argument(
        "--mode",
        choices=["tools", "inline"],
        default="tools",
        help="tools: the model calls SDK tools; inline: the app fetches and the model classifies",
    )
    triage.add_argument("--replay", default=None, help="Render a recorded report JSON instead of calling a model")
    triage.set_defaults(func=run_triage)

    followup = sub.add_parser("followup", help="Draft a maintainer reply in the same session")
    followup.add_argument("--repo", default="openminion/openminion")
    followup.add_argument("--issue", type=int, required=True)
    followup.set_defaults(func=run_followup)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
