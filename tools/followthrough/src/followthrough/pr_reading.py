"""The last maintainer message of an open pull request, read by its own subagent and prompt (ADR 0027).

Only pull requests where a maintainer acted last, more than the window ago, unless their last word is
a change request, are read (`open_prs.needs_reading`). The subagent sees one message through one read-only
tool, `get_last_message`, and answers `LastMessage`: does that message still ask the author for something, and
which words say so. The quote must be found, word for word, in that message (`check`); a verdict
without one is not a follow-up. This is a separate task from the issue reader (`agents.py`): the issue prompt
and its fields do not change, so recorded issue runs still match.

Verdicts are cached by pull request, message time, prompt and model (`[open_prs] readings_cache`, never tracked),
so an unchanged message is not read twice. The cache holds the verdict and whether the quote was found, never text.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from openminion import AgentOutputValidationError, ProviderError, subagent, tool
from pydantic import BaseModel, ConfigDict

from followthrough import agents, config
from followthrough.open_prs import MESSAGE, Verdict
from followthrough.spend import BudgetExceeded, Spend, TurnCost

class LastMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    number: int
    asks_author: bool
    quote: str | None = None


def _flat(text: str) -> str:
    """Line breaks and runs of spaces as one space: the only difference a quote may have from the message."""
    return " ".join(text.split())


def check(reading: LastMessage, message: Mapping[str, Any], quote_max_chars: int) -> Verdict:
    """The quote guard for this task: a non-empty quote, short enough, found word for word in the message."""
    quote = _flat(reading.quote or "")
    quoted = bool(quote) and len(quote) <= quote_max_chars and quote in _flat(str(message.get("text") or ""))
    return Verdict(asks_author=reading.asks_author, quoted=quoted)


def message_view(number: int, message: Mapping[str, Any]) -> dict[str, Any]:
    return {"number": number, "role": "maintainer", "kind": message["kind"], "created_at": message["at"],
            "text": message["text"]}


@dataclass(frozen=True)
class Turn:
    """One model turn, for telemetry: cost and outcome, no text."""

    number: int
    cost: TurnCost
    ok: bool
    problems: tuple[str, ...] = ()
    stats: dict[str, Any] = field(default_factory=dict)
    source: str = "last_message"


@dataclass
class LastMessageReport:
    verdicts: dict[int, Verdict] = field(default_factory=dict)
    failed: list[int] = field(default_factory=list)
    not_reached: list[int] = field(default_factory=list)  # the time or money limit came first
    turns: list[Turn] = field(default_factory=list)
    from_cache: int = 0
    stopped: str | None = None

    def counts(self) -> dict[str, Any]:
        """Counts only: safe to publish."""
        return {"read": len(self.verdicts) - self.from_cache, "from_cache": self.from_cache,
                "failed": len(self.failed), "not_reached": len(self.not_reached),
                "follow_up": sum(1 for v in self.verdicts.values() if v.follow_up),
                "asks_without_quote": sum(1 for v in self.verdicts.values() if v.asks_author and not v.quoted),
                "input_tokens": sum(t.cost.input_tokens for t in self.turns),
                "output_tokens": sum(t.cost.output_tokens for t in self.turns),
                "usd": round(sum(t.cost.usd for t in self.turns), 6), "stopped": self.stopped}


class VerdictCache:
    """`{"<repo>#<number>@<message at>/<task hash>": {"asks_author": bool, "quoted": bool}}`; no text is stored."""

    def __init__(self, path: Path, repo: str, task: str) -> None:
        self.path, self.repo, self._lock = path, repo, threading.Lock()
        self.task = hashlib.sha256(task.encode("utf-8")).hexdigest()[:12]  # another prompt or model reads again
        try:
            self.data: dict[str, dict[str, bool]] = json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            self.data = {}

    def key(self, number: int, message: Mapping[str, Any]) -> str:
        return f"{self.repo}#{number}@{message['at']}/{self.task}"

    def get(self, number: int, message: Mapping[str, Any]) -> Verdict | None:
        row = self.data.get(self.key(number, message))
        return None if row is None else Verdict(bool(row["asks_author"]), bool(row["quoted"]))

    def put(self, number: int, message: Mapping[str, Any], verdict: Verdict) -> None:
        """Saved at once: a sweep that is killed keeps the readings it already paid for."""
        with self._lock:
            self.data[self.key(number, message)] = {"asks_author": verdict.asks_author, "quoted": verdict.quoted}
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fresh = self.path.with_suffix(".tmp")
            fresh.write_text(json.dumps(self.data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
            fresh.replace(self.path)


def read_last_messages(snapshot: Mapping[str, Any], numbers: Iterable[int], *, root: Path, config_path: Path,
                       spend: Spend, now: datetime, policy: Mapping[str, Any],
                       models: Mapping[str, Any] | None = None, prompts: Mapping[str, Any] | None = None,
                       deadline: agents.Deadline | None = None) -> LastMessageReport:
    """One subagent per pull request in `numbers` that carries a last maintainer message; cached verdicts reused."""
    models = models or config.load("models")
    prompts = prompts or config.load("prompts")
    task = prompts["last_message"]
    max_chars = int(policy["guard"]["quote_max_chars"])
    instructions = task["instructions"].format(quote_max_chars=max_chars)
    profile = models["profiles"]["reader"]
    threads = {t["number"]: t for t in snapshot["threads"]}
    cache = VerdictCache(root / policy["open_prs"]["readings_cache"], snapshot["repo"],
                         f"{profile['model']}\n{instructions}\n{task['message']}")
    report = LastMessageReport()
    todo = []
    for number in numbers:
        message = threads.get(number, {}).get(MESSAGE)
        if message is None:
            report.failed.append(number)
        elif (hit := cache.get(number, message)) is not None:
            report.verdicts[number], report.from_cache = hit, report.from_cache + 1
        else:
            todo.append(number)
    if not todo:
        return report
    sid = agents.session_id(snapshot["repo"], now)
    workers = max(1, min(int(models["max_concurrency"]), len(todo)))
    parents, runtimes = agents.parent_pool(config_path, workers, sid)

    def read_one(number: int) -> None:
        if report.stopped or (deadline is not None and time.monotonic() > deadline.at):
            report.stopped = report.stopped or (deadline.message if deadline else None)
            report.not_reached.append(number)
            return
        try:
            held = spend.hold()
        except BudgetExceeded as exc:
            report.stopped = str(exc)
            report.not_reached.append(number)
            return
        parent = parents.get()
        try:
            reading, cost, stats = _turn(parent, number, threads[number][MESSAGE], instructions, task["message"],
                                  profile, spend, held, sid, max_chars)
        finally:
            parents.put(parent)
        if reading is None:
            report.failed.append(number)
            report.turns.append(Turn(number, cost, False, ("no_verdict",), stats))
            return
        verdict = check(reading, threads[number][MESSAGE], max_chars)
        proved = verdict.quoted or not verdict.asks_author
        report.turns.append(Turn(number, cost, proved, () if proved else ("quote_not_found",), stats))
        report.verdicts[number] = verdict
        if proved:  # an unproved request is read again next time
            cache.put(number, threads[number][MESSAGE], verdict)

    try:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(read_one, todo))
    finally:
        for runtime in runtimes:
            runtime.close()
    return report


def _turn(parent: Any, number: int, message: Mapping[str, Any], instructions: str, template: str,
          profile: Mapping[str, Any], spend: Spend, held: float, sid: str,
          max_chars: int) -> tuple[LastMessage | None, TurnCost, dict[str, Any]]:
    captured: dict[str, Any] = {}
    view = message_view(number, message)
    child = subagent(parent, instructions=instructions, model=profile["model"], name=f"last-message-{number}",
                     tools=[_get_last_message(view), _submit_verdict(captured, message, max_chars)], output_type=LastMessage)
    prompt = template.format(number=number)
    try:
        result = child.run(prompt, session_id=f"{agents.thread_session_id(sid, number)}:last-message",
                           timeout_seconds=profile.get("timeout_s"))
    except AgentOutputValidationError:
        cost = spend.forfeit(held, profile["model"])
        try:
            return (LastMessage.model_validate(captured) if captured else None), cost, {}
        except ValueError:
            return None, cost, {}
    except (ProviderError, RuntimeError, TimeoutError, sqlite3.Error):
        return None, spend.forfeit(held, profile["model"]), {}
    chars_in = len(instructions) + len(prompt) + len(json.dumps(view))
    cost = spend.settle(held, profile["model"], result.stats, chars_in, len(result.text))
    output = result.output
    if output.asks_author and not check(output, message, max_chars).quoted:  # the tool call may hold the exact quote
        submitted = LastMessage(**captured) if captured else output
        output = submitted if check(submitted, message, max_chars).follow_up else output
    return output, cost, dict(result.stats)


def _get_last_message(view: Mapping[str, Any]) -> Callable[..., Any]:
    @tool(name="get_last_message", min_scope="READ_ONLY", idempotent=True,
          description="Return the last message a maintainer wrote in this pull request.")
    def get_last_message(number: int) -> dict[str, Any]:
        """Return the last message a maintainer wrote in this pull request."""
        if int(number) != view["number"]:
            return {"error": f"pull request {number} is not the one you were given"}
        return dict(view)

    return get_last_message


def _submit_verdict(captured: dict[str, Any], message: Mapping[str, Any], max_chars: int) -> Callable[..., Any]:
    """Build `submit_verdict`. A quote that is not in the message is sent back once or more within the same turn,
    so the subagent can copy it again; the guard (`check`) still has the last word."""

    @tool(name="submit_verdict", min_scope="READ_ONLY", idempotent=True,
          description="Submit your verdict on the last maintainer message, with every field.")
    def submit_verdict(number: int, asks_author: bool, quote: str | None = None) -> dict[str, Any]:
        """Submit your verdict on the last maintainer message, with every field."""
        captured.update({"number": int(number), "asks_author": bool(asks_author),
                         "quote": None if isinstance(quote, str) and quote.strip().lower() in agents.NULL_STRINGS
                         else quote})
        if asks_author and not check(LastMessage(**captured), message, max_chars).quoted:
            return {"received": False, "problem": f"quote not found in the message, or longer than {max_chars} characters",
                    "next": "copy one short part of the request exactly from the message and call submit_verdict again"}
        return {"received": True, "next": "reply with the same verdict as one JSON object"}

    return submit_verdict
