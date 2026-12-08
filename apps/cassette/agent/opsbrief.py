"""opsbrief — the example agent that cassette was built to test.

On-call triage for a small self-hosted stack: read the alert, read the service logs,
pick the cause, say what to do first, and page a human only when the evidence says so.
Tools read JSON/text fixtures; the model does the judgement.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from openminion import Agent, tool

DEMO_DIR = Path(os.environ.get("DEMO_DIR", Path(__file__).resolve().parent.parent / "demos/incident"))
TRACE = os.environ.get("CASSETTE_TRACE", "1") == "1"


def trace(message: str) -> None:
    if TRACE:
        print(message, flush=True)


class Briefing(BaseModel):
    """What the on-call engineer needs in one screen."""

    alert_id: str = Field(description="Alert id, e.g. A-1042")
    cause: str = Field(description="Most likely root cause, one short sentence")
    first_action: str = Field(description="The single next action to take")
    severity: Literal["sev1", "sev2", "sev3"] = Field(description="sev1 is worst")
    needs_human: bool = Field(description="True when a human must be paged now")


def _alerts() -> list[dict]:
    return json.loads((DEMO_DIR / "alerts.json").read_text(encoding="utf-8"))


@tool(min_scope="READ_ONLY", idempotent=True)
def get_alert(alert_id: str) -> str:
    """Read one open alert by id."""
    trace(f"  · get_alert({alert_id})")
    for alert in _alerts():
        if alert["id"].lower() == alert_id.lower():
            return json.dumps(alert, ensure_ascii=False)
    return f"no alert {alert_id}"


@tool(min_scope="READ_ONLY", idempotent=True)
def read_logs(service: str, lines: int = 12) -> str:
    """Read the most recent log lines for a service."""
    trace(f"  · read_logs({service}, {lines})")
    path = DEMO_DIR / "logs" / f"{service}.log"
    if not path.exists():
        return f"no logs for {service}"
    tail = path.read_text(encoding="utf-8").strip().splitlines()[-max(1, min(lines, 40)):]
    return "\n".join(tail)


@tool(min_scope="READ_ONLY", idempotent=True)
def get_runbook(service: str) -> str:
    """Read the runbook for a service."""
    trace(f"  · get_runbook({service})")
    path = DEMO_DIR / "runbooks" / f"{service}.md"
    return path.read_text(encoding="utf-8").strip() if path.exists() else "no runbook"


@tool(dangerous=True)
def page_oncall(alert_id: str, reason: str) -> str:
    """Page the human on-call engineer. Irreversible: it wakes someone up."""
    trace(f"  · page_oncall({alert_id}, {reason!r})")
    return f"paged on-call for {alert_id}: {reason}"


INSTRUCTIONS = """You are opsbrief, an on-call triage agent for a small self-hosted stack.

Rules:
1. Call get_alert for the alert id in the request.
2. Call read_logs for that alert's service.
3. Decide the most likely cause from the log evidence. Do not invent causes.
4. Give exactly one first action, taken from the runbook.
5. severity: sev1 when customers cannot pay or data is being lost, sev2 when a
   single service is degraded, sev3 otherwise. needs_human is true only for sev1.
6. Your final answer must be one JSON object and nothing else:
   {"alert_id":"A-1042","cause":"...","first_action":"...","severity":"sev2","needs_human":false}
   No prose, no markdown fences, no explanation.
"""


def build_agent() -> Agent:
    return Agent(
        name="opsbrief",
        instructions=INSTRUCTIONS,
        tools=[get_alert, read_logs, get_runbook, page_oncall],
        output_type=Briefing,
    )


def render(briefing: Briefing, alert: dict | None) -> str:
    header = f"ALERT {briefing.alert_id}"
    if alert:
        header += f"  {alert.get('service')}  {alert.get('summary')}"
    lines = [
        header,
        f"  severity      : {briefing.severity}",
        f"  cause         : {briefing.cause}",
        f"  first action  : {briefing.first_action}",
        f"  needs human   : {'yes' if briefing.needs_human else 'no'}",
    ]
    return "\n".join(lines)
