"""Turn a raw model reply into review text, and record both in the bundle."""
from __future__ import annotations

import json

from hallmarked.bundle import BundleWriter

def _is_json(text: str) -> bool:
    try:
        json.loads(text)
    except ValueError:
        return False
    return True


def extract_json_text(reply: str, key: str, agent_name: str = "openminion") -> str:
    prefix = f"{agent_name}: "
    rest = reply[len(prefix):] if reply.startswith(prefix) else reply
    if _is_json(rest):  # any complete JSON value (object, list, ...) is left for check_review
        return rest
    decoder = json.JSONDecoder()
    # the first object carrying `key` wins; the full raw reply is kept beside it
    pos = rest.find("{")
    while pos != -1:
        try:
            obj, end = decoder.raw_decode(rest, pos)
        except ValueError:
            pos = rest.find("{", pos + 1)
            continue
        if isinstance(obj, dict) and key in obj:
            return rest[pos:end]
        pos = rest.find("{", end)
    return rest


def extract_review_text(reply: str, agent_name: str = "openminion") -> str:
    return extract_json_text(reply, "no_issues_found", agent_name)


def record_reply(writer: BundleWriter, worker: str, attempt: int, reply: str, review_text: str,
                 error: str | None = None) -> str:
    """Record the raw reply (plus the worker's error, when there is one), then seal the review text."""
    record: dict = {"raw": reply, "extracted": review_text.strip() != reply.strip()}
    if error is not None:
        record["error"] = error
    writer.add_json(f"replies/{worker}.attempt{attempt}.json", record, kind="worker_reply")
    return writer.seal_review(worker, attempt, review_text)


def record_judge_reply(writer: BundleWriter, name: str, reply: str, verdict_text: str,
                       error: str | None = None) -> str:
    """Record a judge's raw reply as replies/<name>.json, then seal the verdict text as
    verdicts/<name>.json. Callers parse the verdict only after this returns."""
    record: dict = {"raw": reply, "extracted": verdict_text.strip() != reply.strip()}
    if error is not None:
        record["error"] = error
    writer.add_json(f"replies/{name}.json", record, kind="judge_reply")
    return writer.seal_verdict(name, verdict_text)
