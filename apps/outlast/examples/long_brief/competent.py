"""A stub-model script that does the brief's five turns properly.

Offline runs need a model that answers well, so that every failure in a run is one the
run injected on purpose. This script reads which turn a request belongs to from the
message `brief.message_for` wrote, and answers it with the shape that turn expects. Its
section text says that the stub wrote it.

    stub.script = competent(fail_rate=0.54, seed=1)
"""

from __future__ import annotations

import itertools
import json
import random
import re
import threading

from outlast.testing.stub_model import Script, StubReply, request_kind

# A valid value for the freshness block OpenMinion 0.1.27 asks for, in its own
# classifier request and inside its respond(answer, freshness) call.
FRESHNESS = {
    "domain": "general", "time_sensitive": False, "needs_live_data": False,
    "needs_sources": False, "needs_exact_date": False, "answer_mode": "local_only",
}

_TASK = re.compile(r"Task: (plan|section [123]|check)\.")
_TOPIC = re.compile(r"Topic: (.+)")
_HEADING = re.compile(r"Heading: (.+)")


def _user_texts(body: dict) -> list[str]:
    texts = []
    for message in body.get("messages") or []:
        if message.get("role") != "user":
            continue
        content = message.get("content")
        if isinstance(content, list):  # OpenAI content parts
            content = " ".join(part.get("text") or "" for part in content if isinstance(part, dict))
        if isinstance(content, str):
            texts.append(content)
    return texts


def _task_text(body: dict) -> str | None:
    """The newest user message that names a turn of the brief."""
    for text in reversed(_user_texts(body)):
        if _TASK.search(text):
            return text
    return None


def step_of(body: dict) -> str | None:
    """Which of the five turns a request is for ("plan", "section_2", ...), or None."""
    text = _task_text(body)
    return None if text is None else _TASK.search(text).group(1).replace(" ", "_")


def _field(pattern: re.Pattern[str], text: str, default: str) -> str:
    found = pattern.search(text)
    return found.group(1).strip() if found else default


def _answer(body: dict) -> str:
    text = _task_text(body)
    if text is None:
        return "ok"
    step = _TASK.search(text).group(1)
    topic = _field(_TOPIC, text, "the topic")
    if step == "plan":
        return json.dumps({
            "title": topic,
            "sections": ["What matters and why", "What to do, step by step", "What to watch and record"],
        })
    if step == "check":
        return json.dumps({"verdict": "pass", "notes": "Three sections, each on its heading."})
    heading = _field(_HEADING, text, "This section")
    return (
        f"{heading}: this part of the brief on \"{topic}\" would give the farm one clear rule, the "
        "reason behind it and the number to look at each week. The offline stub model wrote "
        "this paragraph. It shows that the turn ran and what it was given, not what a real "
        "model would say about the subject."
    )


def competent(fail_rate: float = 0.0, seed: int | str = 0, *, through_respond: bool = False) -> Script:
    """A script that answers every request of a brief properly, except that each request
    fails with HTTP 502 with probability `fail_rate`.

    Whether request number n fails depends only on `seed` and n, so a run can be repeated.
    OpenMinion's own requests (fact extraction, freshness classifier) are answered with
    valid calls, so a turn costs as few requests as that reply shape allows.
    `through_respond` answers through OpenMinion's respond(answer, freshness) call instead
    of plain text: the shape after which OpenMinion sends no classifier request.
    """
    if not 0.0 <= fail_rate <= 1.0:
        raise ValueError("fail_rate must be between 0 and 1")
    numbers = itertools.count(1)
    lock = threading.Lock()

    def script(body: dict) -> StubReply:
        with lock:
            number = next(numbers)
        if fail_rate and random.Random(f"{seed}:{number}").random() < fail_rate:
            return StubReply(status=502, content="bad gateway")
        kind = request_kind(body)
        if kind == "fact_extraction":
            return StubReply(tool_arguments={"items": []})
        if kind == "freshness_classify":
            return StubReply(tool_arguments={**FRESHNESS, "confidence": 0.9})
        if through_respond:
            return StubReply(tool_name="respond", tool_arguments={"answer": _answer(body), "freshness": FRESHNESS})
        return StubReply(content=_answer(body))

    return script
