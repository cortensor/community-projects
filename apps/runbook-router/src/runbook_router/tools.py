"""The three tools the agent may call, and the boundary around them.

Two are read-only lookups an operator would run anyway; one writes a runbook
stub and is declared ``dangerous=True`` so the runtime asks for confirmation
through the turn's ``approval_callback``. In the demo the stub write is denied
once and approved once: that prompt *is* the permission story.

Everything here returns synthetic demo data. The app never touches a real
metric system or log store in this repository.
"""

from __future__ import annotations

from pathlib import Path

from openminion import tool

DEMO_METRICS = {
    "payments_webhook_http_5xx_ratio": "0.071 (7.1% of deliveries, last 15m)",
    "queue.dlq_depth": "412 messages",
    "db.pool.wait_queue": "38 waiters, 87% in use",
    "api.p99_latency_ms": "1240 ms",
    "tls.cert_days_left": "6 days",
}

DEMO_LOGS = {
    "payments-webhook": [
        'ERROR webhook delivery failed status=500 signature=ok event=evt_1042',
        'ERROR persistence failed: too many clients already',
        'WARN  dead-letter queue depth=412',
    ],
    "api": [
        "INFO  partner responded 429, retry scheduled",
        "WARN  p99 above 1200ms for 9 minutes",
    ],
}


@tool(min_scope="READ_ONLY", idempotent=True)
def lookup_metrics(metric: str, window_minutes: int = 15) -> str:
    """Read one operational metric for the last N minutes (demo data)."""

    value = DEMO_METRICS.get(metric.strip())
    if value is None:
        known = ", ".join(sorted(DEMO_METRICS))
        return f"unknown metric {metric!r}; demo metrics: {known}"
    return f"{metric} (last {window_minutes}m): {value}"


@tool(min_scope="READ_ONLY", idempotent=True)
def read_log_tail(service: str, lines: int = 50) -> str:
    """Read the tail of a service log (demo data, never a real log store)."""

    entries = DEMO_LOGS.get(service.strip())
    if entries is None:
        return f"unknown service {service!r}; demo services: {', '.join(sorted(DEMO_LOGS))}"
    count = max(1, min(int(lines), 200))
    return "\n".join(entries[-count:])


@tool(dangerous=True)
def write_stub(skill_id: str, title: str, reason: str, runbook_dir: str = "runbooks") -> str:
    """Create a stub runbook for a gap the assistant found. Requires approval."""

    directory = Path(runbook_dir)
    directory.mkdir(parents=True, exist_ok=True)
    safe = "".join(character if character.isalnum() or character in "-_" else "-" for character in skill_id)
    path = directory / f"{safe}.md"
    if path.exists():
        return f"refused: {path} already exists; edit it instead of stubbing"
    marker = safe.upper().replace("-", "-")[:5]
    path.write_text(
        "---\n"
        f"name: {safe}\n"
        f"description: STUB - {title}\n"
        "status: draft\n"
        "risk: low\n"
        "tags: [stub, gap]\n"
        "version: 0\n"
        "---\n\n"
        f"<!--marker:{marker}S-->\n\n"
        "## Summary\n\n"
        f"Stub created because: {reason}\n\n"
        "## Procedure\n\n"
        "1. Fill in the missing procedure.\n\n"
        f"<!--marker:{marker}E-->\n",
        encoding="utf-8",
    )
    return f"wrote {path}"


def read_only_tools() -> list:
    return [lookup_metrics, read_log_tail]


def all_tools() -> list:
    return [lookup_metrics, read_log_tail, write_stub]
