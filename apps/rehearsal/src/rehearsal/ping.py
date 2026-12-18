"""`rehearse ping`: is the key good, is the model id right, and does the provider accept the
requests OpenMinion actually sends? About a minute, so a rehearsal never fails halfway on setup."""

from __future__ import annotations

import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .agents import run_actor
from .observe import SELECTOR_MARKER, request_text, response_text
from .providers import Target
from .recorder import Recorder
from .stub import StubModel
from .workspace import Workspace

PING_SKILL = """---
id: ping-plan
name: Ping Plan
description: Turn a goal into a short plan.
---

# Skill Card
- **Goal:** A short plan.
- **Triggers:** planning, rollout.

# Procedure
## Step 1 - Restate the goal
One sentence.

## Step 2 - List the steps
Three steps.

# Checks
- Has three steps.
"""

HINTS = {
    400: "the provider rejected part of the request",
    401: "the key was rejected; check it in .env",
    403: "this key may not use this model or endpoint",
    404: "model or endpoint not found; check --model / --base-url",
    413: "request too large for this plan (Groq's free tier allows 8K tokens/min; one OpenMinion turn is ~10K)",
    422: "the provider rejected part of the request",
    429: "still rate limited after retries; wait a minute or raise --pace",
}


@dataclass
class PingResult:
    kind: str
    status: int
    seconds: float
    detail: str
    prompt_tokens: int | None = None

    @property
    def ok(self) -> bool:
        return self.status == 200


def _kind(body: dict[str, Any]) -> str:
    text = request_text(body)
    if SELECTOR_MARKER in text:
        return "skill picker"
    if "freshness-routing classifier" in text:
        return "freshness classifier"
    if "[SKILL SNIPPET]" in text:
        return f"answer turn (skill + {len(body.get('tools') or [])} tools)"
    return "other structured call" if body.get("tools") else "other call"


def _usage(payload: Any) -> int | None:
    usage = payload.get("usage") if isinstance(payload, dict) else None
    value = usage.get("prompt_tokens") if isinstance(usage, dict) else None
    return int(value) if isinstance(value, (int, float)) else None


def _detail(status: int, payload: Any) -> str:
    if status == 200:
        text = " ".join(response_text(payload).split())
        return (text[:70] + "…") if len(text) > 70 else (text or "(empty reply)")
    err = payload.get("error") if isinstance(payload, dict) else None
    message = (err.get("message") if isinstance(err, dict) else None) or str(err or payload)
    hint = HINTS.get(status)
    return (f"{hint}: {message}" if hint else str(message))[:300]


def capture_shapes(model: str) -> dict[str, dict[str, Any]]:
    """Run one OpenMinion turn against the local stub (no network) and keep one request of each kind."""
    cap = Recorder(responder=StubModel())
    url = cap.start()
    try:
        with tempfile.TemporaryDirectory(prefix="rehearsal-ping-") as tmp:
            ws = Workspace(tmp)
            try:
                ws.activate()
                ws.configure(base_url=url, model=model)
                skill = Path(tmp) / "ping-plan" / "SKILL.md"
                skill.parent.mkdir(parents=True)
                skill.write_text(PING_SKILL, encoding="utf-8")
                ingested = ws.ingest(skill)
                ws.admit(ingested, reason="rehearsal ping", check="ping", evidence_ref="rehearsal://ping")
                run_actor(str(ws.config_path), "Plan the rollout of a new billing page.", session_id="rehearsal-ping", timeout=120)
            finally:
                ws.close()
    finally:
        cap.stop()
    shapes: dict[str, dict[str, Any]] = {}
    for ex in cap.exchanges:
        shapes.setdefault(_kind(ex["request"]), ex["request"])
    return shapes


def ping(target: Target, *, shapes: bool = True, progress: Callable[[str], None] = lambda _m: None) -> list[PingResult]:
    rec = Recorder(upstream_base_url=target.base_url, api_key=target.api_key, pace_seconds=target.pace_seconds, max_attempts=3)
    results: list[PingResult] = []
    try:
        progress("sending a one-line request")
        tiny = {"model": target.model, "messages": [{"role": "user", "content": "Reply with the single word: ready"}]}
        status, payload, _, secs = rec.send(tiny)
        results.append(PingResult("one-line request", status, secs, _detail(status, payload), _usage(payload)))
        if status != 200 or not shapes:
            return results
        progress("capturing the requests OpenMinion sends (one local turn, no network)")
        for kind, body in capture_shapes(target.model).items():
            progress(f"sending: {kind}")
            status, payload, _, secs = rec.send(dict(body, model=target.model))
            results.append(PingResult(kind, status, secs, _detail(status, payload), _usage(payload)))
    finally:
        rec.stop()
    return results
