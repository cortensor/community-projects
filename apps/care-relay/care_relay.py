"""A synthetic family handoff, with proposals generated through OpenMinion."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3

from openminion import APIRuntime, Agent, ProviderError, TurnTimeoutError, tool

ROSTER = {
    "wednesday": {"transport": "Alex", "escort": "Morgan", "shopping": "Jamie"},
    "thursday": {"transport": "Morgan", "shopping": "Alex"},
}
LABELS = {
    "transport": "Clinic transport (round trip)",
    "escort": "Clinic accompaniment",
    "shopping": "Afternoon essentials shopping",
}
DAYS = {
    "wednesday": r"\bwednesday\b|星期三|[周週]三",
    "thursday": r"\bthursday\b|星期四|[周週]四",
}
REQUEST = (
    "Mom has a follow-up on Wednesday. I cannot drive her that morning. "
    "Please arrange a ride and someone to accompany her. She also needs "
    "essentials picked up in the afternoon."
)
INSTRUCTIONS = """You coordinate synthetic household logistics. For a new
request, return a JSON tool call with no prose. Example for Thursday shopping:
{"tool_calls":[{"name":"lookup_availability","arguments":{"day":"thursday","tasks":"shopping"}}]}
Copy the weekday from the request as lowercase English. Use keys transport
(round-trip ride), escort (accompany at the clinic), and shopping (essentials).
Include all requested keys and separate them with commas. After receiving a
tool result, reply briefly. Never provide medical advice."""


def _metadata_count(result, key):
    """Parse a turn-metadata counter; dirty values reject instead of crashing."""
    raw = str(result.metadata.get(key, "0") or "0").strip()
    return int(raw) if raw.isdigit() else -1


def evaluate_result(result, calls):
    """Decide whether the SDK run produced a trustworthy proposal.

    The turn metadata (tool_execution_count, tool_verified) is the SDK's own
    record of what actually ran; the closure list confirms the app tool fired
    exactly once with a single, unambiguous proposal.
    """
    executed = _metadata_count(result, "tool_execution_count")
    verified = str(result.metadata.get("tool_verified", "")).lower() == "true"
    distinct = {(day, tuple(sorted(picks.items()))) for day, picks in calls}
    if result.run_state != "completed":
        return None, f"run_state={result.run_state}"
    if executed < 1 or not verified or len(distinct) != 1:
        return None, "completed-without-tool"
    if executed != len(calls):
        # Metadata and the app-observed invocations disagree; trust neither.
        return None, "completed-without-tool"
    return calls[-1], "ok"


def proposal(root, message):
    requested_days = {day for day, pattern in DAYS.items() if re.search(pattern, message, re.I)}
    if len(requested_days) != 1:
        print("Name one supported weekday (Wednesday or Thursday), then retry.")
        return None
    model = os.environ.get("CARERELAY_MODEL", "qwen2.5-1.5b-instruct")
    providers = {
        "openai": {
            "base_url": os.environ.get("CARERELAY_BASE_URL", "http://127.0.0.1:8088/v1"),
            "api_key_env": "CARERELAY_API_KEY",
            "model": model,
            "temperature": 0,
            "max_tokens": 180,
            "timeout_seconds": 120,
            "tool_call_strategy": "native",
        }
    }
    config = root / "agents.json"
    config.write_text(json.dumps({
        "agents": {"care-relay": {"provider": "openai", "default_channel": "console"}},
        "default_agent": "care-relay",
        "brain": {"auto_fact_extraction": {"enabled": False}},
        "providers": providers,
    }))
    calls = []

    @tool(min_scope="READ_ONLY", idempotent=True)
    def lookup_availability(day: str, tasks: str) -> str:
        """Find authorized caregivers. day is a weekday; tasks are comma-separated task keys."""
        day = day.strip().lower()
        keys = list(dict.fromkeys(key.strip().lower() for key in tasks.split(",")))
        if day not in requested_days or any(key not in LABELS for key in keys):
            return "Use Wednesday or Thursday and valid task keys."
        picks = {key: ROSTER[day].get(key) for key in keys}
        calls.append((day, picks))
        print(f"SDK tool lookup_availability({day}, {', '.join(keys)})", flush=True)
        return json.dumps(picks)

    runtime = APIRuntime.from_config_path(
        str(config), home_root=root / "home", data_root=root / "runtime",
        logging_mode="interactive"
    )
    try:
        with Agent(
            runtime=runtime, instructions=INSTRUCTIONS,
            tools=[lookup_availability], forced_tools=["lookup_availability"],
        ) as agent:
            print(f"OpenMinion → {model}", flush=True)
            result = agent.run(
                f"Family request: {message}\n"
                "Respond by calling lookup_availability with the weekday and the requested task keys.",
                timeout_seconds=420,
            )
    finally:
        runtime.close()

    print(f"SDK session {result.session_id} | state {result.run_state}")
    plan, outcome = evaluate_result(result, calls)
    print(f"SDK tools executed {result.metadata.get('tool_execution_count', '0')} "
          f"| verified {result.metadata.get('tool_verified', 'n/a')}", flush=True)
    if plan is None:
        if outcome == "completed-without-tool":
            print(
                "The turn completed without executing the availability lookup. "
                "This matches the native tool parsing rough edge; see "
                "BUILDING_BLOCKS_TESTED.md. No assignments saved."
            )
        else:
            print(f"No proposal ({outcome}). Provide a supported weekday and the logistics you need, then retry.")
        return None
    return plan


def connect(root):
    db = sqlite3.connect(root / "board.sqlite3")
    try:
        db.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY, day TEXT NOT NULL,
                task TEXT NOT NULL, person TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('pending', 'accepted', 'done'))
            )
        """)
    except Exception:
        db.close()
        raise
    return db


def assign(db, day, picks, confirm):
    for key, person in picks.items():
        print(f"  {LABELS[key]} → {person or 'Uncovered'}")
    if any(person is None for person in picks.values()):
        print("The request has uncovered tasks. No assignments saved.")
        return
    try:
        answer = confirm("Type APPROVE to assign these tasks: ")
    except EOFError:
        answer = ""
    if answer.strip() != "APPROVE":
        print("Proposal declined. No assignments saved.")
        return
    with db:
        db.executemany(
            "INSERT INTO tasks(day, task, person, status) VALUES (?, ?, ?, 'pending')",
            [(day, key, person) for key, person in picks.items()],
        )


def advance(db, task_id, action):
    previous, target = {
        "accept": ("pending", "accepted"), "complete": ("accepted", "done")
    }[action]
    with db:
        cursor = db.execute(
            "UPDATE tasks SET status=? WHERE id=? AND status=?", (target, task_id, previous)
        )
    return cursor.rowcount == 1


def board(db):
    rows = db.execute("SELECT id, day, task, person, status FROM tasks ORDER BY id").fetchall()
    print("Family task board")
    if not rows:
        print("  No assigned tasks.")
    for task_id, day, key, person, status in rows:
        reminder = " | Reminder: awaiting acceptance" if status == "pending" else ""
        label = LABELS.get(key, key)
        print(f"  #{task_id} {day.title()} | {label} | {person} | {status}{reminder}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=Path(".care-relay"))
    commands = parser.add_subparsers(dest="command", required=True)
    propose = commands.add_parser("propose")
    propose.add_argument("request", nargs="?", default=REQUEST)
    commands.add_parser("board")
    for action in ("accept", "complete"):
        commands.add_parser(action).add_argument("task_id", type=int)
    args = parser.parse_args()
    root = args.state.resolve()
    if root.exists() and not root.is_dir():
        parser.error(f"--state must be a directory, got a file: {root}")
    root.mkdir(parents=True, exist_ok=True)

    with closing(connect(root)) as db:
        if args.command == "propose":
            print(f"Request: {args.request}")
            try:
                plan = proposal(root, args.request)
            except TurnTimeoutError:
                print("Model run timed out. No assignments saved.")
                return 1
            except ProviderError as exc:
                print(f"Model request failed ({exc.code}). Check model server and configuration.")
                return 1
            if plan is None:
                return 2
            day, picks = plan
            print(f"Proposed assignments for {day.title()}")
            assign(db, day, picks, input)
        elif args.command != "board" and not advance(db, args.task_id, args.command):
            print("Task missing or transition unavailable.")
            return 2
        board(db)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
