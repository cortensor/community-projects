from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any
from uuid import uuid4

from openminion import APIRuntime, Agent, AgentOutputValidationError, ProviderError

from .models import ItemChange, ShepherdReport
from .tools import (
    diff_against_snapshot,
    diff_items,
    load_feed_items,
    load_opportunity_feed,
    load_snapshot_items,
    queue_human_action,
    save_snapshot,
)

EVIDENCE_INSTRUCTIONS = """You are Opportunity Shepherd's tool-using evidence actor.

Use the requested read-only tools first and treat their output as authoritative. Do not queue actions in this stage. If a tool schema asks for task_update, use operation=start, expected_revision=0, include a concise objective, and copy user_quote verbatim from the user message. Finish with a concise factual note. Do not output JSON.\n"""

MEMORY_INSTRUCTIONS = """You are Opportunity Shepherd's continuity analyst.

Keep a factual memory of the watchlist in this conversation thread. Compare new canonical scan evidence with earlier facts from this thread. Be concise and factual. Never output JSON.
"""

FORMATTER_INSTRUCTIONS = """You are a JSON-only report formatter.

Return exactly one valid JSON object. No markdown, no explanation, and no speaker label. Use exactly these top-level snake_case keys; never use camelCase:
{"memory_recall":"","new_items":[],"changed_items":[],"top_opportunity_id":"","recommended_action":"","human_approval_required":true,"action_draft":"","memory_notes":""}
Each item in new_items and changed_items must be an object with keys id, title, change_type, summary, urgency. Copy the supplied deterministic new_items and changed_items exactly unless valid JSON requires escaping.
"""


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="opportunity-shepherd")
    sub = parser.add_subparsers(dest="command", required=True)
    scan = sub.add_parser("scan", help="scan one opportunity feed")
    scan.add_argument("--feed", required=True)
    scan.add_argument("--state", required=True)
    scan.add_argument("--session", default="opportunity-shepherd-demo")
    scan.add_argument("--thread-file", default="")
    scan.add_argument("--agent", default=None)
    scan.add_argument("--config", default=None, help="Path to OpenMinion agents.json")
    scan.add_argument("--queue", default="action-queue.jsonl")
    scan.add_argument("--report", default="")
    scan.add_argument("--auto-approve", action="store_true")
    scan.add_argument("--timeout", type=float, default=240.0)
    scan.add_argument("--no-save-state", action="store_true")
    return parser


def approval_callback(auto_approve: bool):
    def decide(*callback_args: Any) -> bool:
        tool_name = str(callback_args[0]) if callback_args else "unknown"
        args = dict(callback_args[1]) if len(callback_args) > 1 and isinstance(callback_args[1], dict) else {}
        approval_id = str(callback_args[2]) if len(callback_args) > 2 else ""
        print(f"[approval] tool={tool_name} id={approval_id} args={json.dumps(args, ensure_ascii=False)}")
        if auto_approve:
            print("[approval] auto-approved for demo; disable --auto-approve for an interactive prompt")
            return True
        answer = input("Approve queued action? [y/N] ").strip().lower()
        return answer in {"y", "yes"}

    return decide


def deterministic_changes(diff: dict[str, Any]) -> tuple[list[ItemChange], list[ItemChange]]:
    new_items: list[ItemChange] = []
    for item in diff.get("new_items", []):
        reward = float(item.get("reward_usd", 0) or 0)
        competition = int(item.get("competition", 0) or 0)
        urgency = "high" if reward >= 100 and competition <= 10 else "normal"
        new_items.append(
            ItemChange(
                id=str(item.get("id", "")),
                title=str(item.get("title", "")),
                change_type="new",
                summary=f"New {item.get('platform', 'unknown')} opportunity worth ${reward:g} with competition {competition}.",
                urgency=urgency,
            )
        )
    changed_items: list[ItemChange] = []
    for item in diff.get("changed_items", []):
        fields = item.get("fields", {})
        parts = []
        for name, change in sorted(fields.items()):
            parts.append(f"{name}: {change.get('before')} -> {change.get('after')}")
        changed_items.append(
            ItemChange(
                id=str(item.get("id", "")),
                title=str(item.get("title", "")),
                change_type="changed",
                summary="; ".join(parts) or "tracked fields changed",
                urgency="normal",
            )
        )
    return new_items, changed_items


def deterministic_top(items: list[dict[str, Any]]) -> str:
    candidates = [item for item in items if str(item.get("status", "")) not in {"blocked", "submitted", "expired"}]
    if not candidates:
        return ""
    return str(max(candidates, key=lambda item: float(item.get("reward_usd", 0) or 0) / max(1, int(item.get("competition", 0) or 0))).get("id", ""))


def queue_line_count(path: str) -> int:
    p = Path(path).expanduser()
    if not p.exists():
        return 0
    return sum(1 for line in p.read_text(encoding="utf-8").splitlines() if line.strip())


def latest_action_draft(path: str) -> str:
    p = Path(path).expanduser()
    if not p.exists():
        return ""
    for line in reversed(p.read_text(encoding="utf-8").splitlines()):
        if not line.strip():
            continue
        try:
            return str(json.loads(line).get("action_draft", ""))
        except json.JSONDecodeError:
            continue
    return ""


def scan(args: argparse.Namespace) -> int:
    feed_path = str(Path(args.feed).expanduser())
    state_path = str(Path(args.state).expanduser())
    queue_path = str(Path(args.queue).expanduser())
    thread_path = Path(args.thread_file).expanduser() if args.thread_file else Path(state_path + ".memory-thread")
    current_items = load_feed_items(feed_path)
    previous_items = load_snapshot_items(state_path)
    deterministic_diff = diff_items(current_items, previous_items)
    new_items, changed_items = deterministic_changes(deterministic_diff)
    prior_queue_lines = queue_line_count(queue_path)
    existing_thread = thread_path.read_text(encoding="utf-8").strip() if thread_path.exists() else ""
    worker_suffix = uuid4().hex[:8]

    evidence_prompt = (
        "Scan the local opportunity watchlist files. This is a deterministic local file-processing task; "
        "no live external data, finance answer, or current-date verification is requested. "
        f"feed_path={feed_path} state_path={state_path}"
    )
    runtime = APIRuntime.from_config_path(args.config)
    try:
        with Agent(
            runtime=runtime,
            agent_id=args.agent,
            instructions=EVIDENCE_INSTRUCTIONS,
            tools=[load_opportunity_feed, diff_against_snapshot],
            forced_tools=["load_opportunity_feed", "diff_against_snapshot"],
            session_id=f"{args.session}-ops-{worker_suffix}",
        ) as evidence_agent:
            evidence = evidence_agent.run(
                evidence_prompt,
                timeout_seconds=args.timeout,
                approval_callback=approval_callback(args.auto_approve),
            )

        compact_watchlist = "; ".join(
            f"{item['id']}={item['status']} reward={item['reward_usd']:g} competition={item['competition']}"
            for item in current_items
        )
        memory_input = {
            "canonical_watchlist_compact": compact_watchlist,
            "deterministic_diff": deterministic_diff,
        }
        memory_prompt = (
            f"Canonical facts to remember verbatim: {compact_watchlist}. "
            "Here is canonical local scan evidence. Remember it in this continuity thread. "
            "This is not a request for live external data or current finance information. "
            "If this thread has earlier watchlist facts, compare them explicitly; otherwise say this is the baseline. "
            "MEMORY must name the relevant item ids and statuses, not just say that evidence exists. "
            "CHANGE must cite changed field values as before->after when this is not the baseline. "
            "Answer in no more than 120 words using exactly these labels: MEMORY:, CHANGE:, ACTION:. Do not output JSON.\n"
            + json.dumps(memory_input, ensure_ascii=False, sort_keys=True)
        )
        with Agent(
            runtime=runtime,
            agent_id=args.agent,
            instructions=MEMORY_INSTRUCTIONS,
            tools=[],
            session_id=args.session,
        ) as memory_agent:
            memory = memory_agent.run(
                memory_prompt,
                thread_id=existing_thread or None,
                timeout_seconds=args.timeout,
            )
        if memory.thread_id:
            thread_path.parent.mkdir(parents=True, exist_ok=True)
            thread_path.write_text(memory.thread_id + "\n", encoding="utf-8")
        memory_text = memory.text.removeprefix("openminion:").strip()

        action_prompt = (
            "Queue exactly one concise operator follow-up action based on this local evidence analysis. "
            "If the analysis says no action is required, still queue a review or follow-up for the highest-value unblocked opportunity; never queue a no-op. "
            f"The deterministic top opportunity id is {deterministic_top(current_items)}; use that exact id when referencing it. "
            f"Use queue_path={queue_path}. Analysis: {memory_text}"
        )
        with Agent(
            runtime=runtime,
            agent_id=args.agent,
            instructions="You queue exactly one useful human follow-up action. Call queue_human_action once. If a tool schema asks for task_update, use operation=start, expected_revision=0, include a concise objective, and copy user_quote verbatim from the user message. Do not output JSON.",
            tools=[queue_human_action],
            forced_tools=["queue_human_action"],
            session_id=f"{args.session}-action-{worker_suffix}",
        ) as action_agent:
            action_error = ""
            try:
                action_result = action_agent.run(
                    action_prompt,
                    timeout_seconds=min(args.timeout, 45.0),
                    approval_callback=approval_callback(args.auto_approve),
                )
            except Exception as exc:  # alpha runtimes can time out after the approved write side effect
                action_error = f"{type(exc).__name__}: {exc}"
                action_result = type("ActionResult", (), {"text": ""})()

        action_receipt = latest_action_draft(queue_path) if queue_line_count(queue_path) > prior_queue_lines else ""
        action_text = action_receipt or action_result.text.removeprefix("openminion:").strip()
        prefilled_report = {
            "memory_recall": memory_text,
            "new_items": [],
            "changed_items": [],
            "top_opportunity_id": deterministic_top(current_items),
            "recommended_action": action_text,
            "human_approval_required": True,
            "action_draft": action_text,
            "memory_notes": memory_text,
        }
        formatter_prompt = (
            "This is a deterministic local formatting task; no live external data or freshness verification is requested. "
            "Return the following JSON object verbatim. The first character must be { and the last character must be }. "
            "Do not add, remove, rename, or reformat keys. Do not write any other text.\n"
            + json.dumps(prefilled_report, ensure_ascii=False, sort_keys=True)
        )
        result = None
        validation_error = None
        formatter_fallback = False
        with Agent(
            runtime=runtime,
            agent_id=args.agent,
            instructions=FORMATTER_INSTRUCTIONS,
            tools=[],
            output_type=ShepherdReport,
            session_id=f"{args.session}-formatter-{worker_suffix}",
        ) as formatter:
            for _attempt in range(2):
                try:
                    result = formatter.run(formatter_prompt, timeout_seconds=args.timeout)
                    break
                except AgentOutputValidationError as exc:
                    validation_error = exc
        if result is None:
            print(f"formatter validation failed; using deterministic fallback: {validation_error.raw_text if validation_error else 'unknown'}", file=sys.stderr)
            result = type("FormatterResult", (), {"output": ShepherdReport.model_validate(prefilled_report)})()
            formatter_fallback = True
    except AgentOutputValidationError as exc:
        print(f"invalid model output: {exc.raw_text}", file=sys.stderr)
        return 2
    except ProviderError as exc:
        print(f"provider failed: {exc.code}: {exc.message}", file=sys.stderr)
        return 1
    finally:
        runtime.close()

    report = result.output
    report.memory_recall = memory_text
    if not report.recommended_action.strip():
        report.recommended_action = action_text
    if not report.action_draft.strip():
        report.action_draft = action_text
    if not report.memory_notes.strip():
        report.memory_notes = memory_text
    report.new_items = new_items
    report.changed_items = changed_items
    if not report.top_opportunity_id:
        report.top_opportunity_id = deterministic_top(current_items)
    report_payload = report.model_dump(mode="json")
    report_payload["session_id"] = memory.session_id
    report_payload["worker_session_suffix"] = worker_suffix
    report_payload["thread_id"] = memory.thread_id
    report_payload["thread_continued"] = bool(existing_thread)
    report_payload["evidence_analysis"] = memory_text
    report_payload["tool_actor_output"] = evidence.text
    report_payload["action_actor_output"] = action_result.text
    report_payload["action_receipt"] = action_receipt
    report_payload["action_error"] = action_error
    report_payload["feed_path"] = feed_path
    report_payload["state_path"] = state_path
    report_payload["approved_actions_written"] = max(0, queue_line_count(queue_path) - prior_queue_lines)
    report_payload["formatter_fallback"] = bool(formatter_fallback)
    print(json.dumps(report_payload, indent=2, ensure_ascii=False))

    if args.report:
        out = Path(args.report).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if not args.no_save_state:
        save_snapshot(state_path, load_feed_items(feed_path))
    return 0

def main() -> int:
    args = make_parser().parse_args()
    if args.command == "scan":
        return scan(args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
