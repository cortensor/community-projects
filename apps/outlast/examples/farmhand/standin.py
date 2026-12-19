"""A stub-model script that reads the fixture messages the way a careful model would.

Offline there is no model, so this script stands in for one: it finds the report in the
request, looks it up in the fixtures and replies with the events that message states.
That makes every failure in an offline run one the run put there on purpose. It says
nothing about how well a real model reads Pidgin: that is measured live, against the same
fixtures.

    stub.script = reader(load_fixtures(), fail_rate=0.5, seed=7,
                         first={"We don sell 18 crate, 4,600 per crate, cash": [...]})

`first` and `second` replace what the first or the second reader says about a message, to
play a model that misreads.
"""

from __future__ import annotations

import itertools
import json
import random
import re
import threading

from examples.long_brief.competent import FRESHNESS
from outlast.testing.stub_model import Script, StubReply, request_kind

_TASK = re.compile(r"Task: (read|second reading)\.\nReport:\n(.*)\nEnd of report\.", re.S)


def task_of(body: dict) -> tuple[str, str] | None:
    """("read" or "second_read", the report's text) for a request of the farm workflow."""
    for message in reversed(body.get("messages") or []):
        if message.get("role") != "user":
            continue
        content = message.get("content")
        if isinstance(content, list):  # OpenAI content parts
            content = " ".join(part.get("text") or "" for part in content if isinstance(part, dict))
        found = _TASK.search(content) if isinstance(content, str) else None
        if found:
            return found.group(1).replace("second reading", "second_read"), found.group(2)
    return None


def reader(
    fixtures: list[dict],
    *,
    fail_rate: float = 0.0,
    seed: int | str = 0,
    first: dict[str, list[dict]] | None = None,
    second: dict[str, list[dict]] | None = None,
    through_respond: bool = False,
) -> Script:
    """A script that answers both readings of every fixture message, except that each
    request fails with HTTP 502 with probability `fail_rate` (decided by `seed` and the
    request's number, so a run can be repeated). A message that is not a fixture gets no
    events."""
    if not 0.0 <= fail_rate <= 1.0:
        raise ValueError("fail_rate must be between 0 and 1")
    truth = {fixture["text"]: fixture["events"] for fixture in fixtures}
    says = {"read": {**truth, **(first or {})}, "second_read": {**truth, **(second or {})}}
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
        task = task_of(body)
        events = [] if task is None else says[task[0]].get(task[1], [])
        answer = json.dumps({"events": events})
        if through_respond:
            return StubReply(tool_name="respond", tool_arguments={"answer": answer, "freshness": FRESHNESS})
        return StubReply(content=answer)

    return script
