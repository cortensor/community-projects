"""Optional Sentry reporting for unattended runs.

Sentry is enabled only when ``SENTRY_DSN`` is set. Every event written to the run log is
checked by :func:`classify_event`; anything that is not a plain success (failed collection,
error field, restart, incident draft, blocked or corrected report, failed health probe,
memory maintenance result) is sent as a Sentry event with the event type and source as tags.
Unhandled exceptions are captured by the SDK itself. No message bodies, chat IDs or keys are
attached; only the run-log fields listed in ``_SAFE_FIELDS``.
"""

from __future__ import annotations

import logging
import os
import re
from importlib import metadata
from typing import Any

try:  # pragma: no cover - import guard
    import sentry_sdk
    from sentry_sdk.integrations.logging import LoggingIntegration
except ImportError:  # pragma: no cover
    sentry_sdk = None  # type: ignore[assignment]
    LoggingIntegration = None  # type: ignore[assignment]

_ENABLED = False

_SAFE_FIELDS = (
    "source",
    "ok",
    "status_code",
    "latency_ms",
    "error",
    "transient_error",
    "degraded",
    "watches_skipped",
    "delivered",
    "delivery_status",
    "reason",
    "cycle",
    "incident_id",
    "metric_name",
    "verdict",
    "corrected",
    "report_date",
    "grounding_ok",
    "doctor_ok",
    "disk_warning",
    "process_rss_mb",
    "provider",
    "model",
    "reason_code",
)


# Secrets can hide inside other strings: the Telegram Bot API puts the bot token in the
# request path, and httpx logs every request URL at INFO. Events are therefore scrubbed by
# value (every secret-looking environment variable) and by pattern before they leave.
_SECRET_ENV_HINTS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "DSN", "PRIVATE", "SEED", "MNEMONIC")
_SECRET_PATTERNS = (
    re.compile(r"bot\d{5,}:[A-Za-z0-9_-]{20,}"),  # Telegram bot token in an API URL
    re.compile(r"\d{5,}:AA[A-Za-z0-9_-]{30,}"),  # bare Telegram bot token
    re.compile(r"sk-or-v1-[A-Za-z0-9]{16,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{32,}"),
)
_FILTERED = "[Filtered]"


def _secret_values() -> list[str]:
    values = {
        v.strip()
        for k, v in os.environ.items()
        if any(h in k.upper() for h in _SECRET_ENV_HINTS) and len(v.strip()) >= 8
    }
    return sorted(values, key=len, reverse=True)


def scrub_text(text: str, secrets: list[str] | None = None) -> str:
    """Replace every known secret value and secret-shaped token in text."""
    out = text
    for value in secrets if secrets is not None else _secret_values():
        if value in out:
            out = out.replace(value, _FILTERED)
    for pattern in _SECRET_PATTERNS:
        out = pattern.sub(_FILTERED, out)
    return out


def scrub_payload(obj: Any, secrets: list[str] | None = None) -> Any:
    """Recursively scrub strings inside a Sentry event or breadcrumb."""
    known = secrets if secrets is not None else _secret_values()
    if isinstance(obj, str):
        return scrub_text(obj, known)
    if isinstance(obj, dict):
        return {k: scrub_payload(v, known) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return type(obj)(scrub_payload(v, known) for v in obj)
    return obj


def is_portal_compare_echo(event: Any) -> bool:
    """OpenMinion logs its own 'gateway turn failed' line when a Portal side-by-side turn
    times out. The comparison already records that outcome (run log, status page), so the
    log line would only be a second copy of the same measurement."""
    if not isinstance(event, dict):
        return False
    # sentry_sdk's logging integration puts the format string ("... session_id=%s ...") in
    # logentry.message and the rendered line in logentry.formatted; read the rendered one.
    entry = event.get("logentry") or {}
    msg = str(entry.get("formatted") or entry.get("message") or event.get("message") or "")
    return msg.startswith("gateway turn failed") and "-portal " in (msg + " ")


def _before_send(event: Any, _hint: Any) -> Any:
    if is_portal_compare_echo(event):
        return None
    return scrub_payload(event)


def _before_breadcrumb(crumb: Any, _hint: Any) -> Any:
    return scrub_payload(crumb)


def init_sentry(*, dsn: str | None = None, environment: str | None = None) -> bool:
    """Initialise Sentry once if a DSN is configured. Returns True when reporting is active."""
    global _ENABLED
    if _ENABLED:
        return True
    dsn = (dsn if dsn is not None else os.environ.get("SENTRY_DSN", "")).strip()
    if not dsn or sentry_sdk is None or os.environ.get("PYTEST_CURRENT_TEST"):
        return False
    try:
        version = metadata.version("cortensor-night-shift")
    except metadata.PackageNotFoundError:  # pragma: no cover
        version = "0.0.0"
    sentry_sdk.init(
        dsn=dsn,
        environment=environment or os.environ.get("SENTRY_ENVIRONMENT", "production"),
        release=f"night-shift@{version}",
        traces_sample_rate=0.0,
        send_default_pii=False,
        # Frame variables can hold request URLs and config objects; leave them out.
        include_local_variables=False,
        before_send=_before_send,
        before_breadcrumb=_before_breadcrumb,
        server_name=os.environ.get("SENTRY_SERVER_NAME", "night-shift"),
        integrations=[LoggingIntegration(level=logging.INFO, event_level=logging.WARNING)],
    )
    # httpx logs full request URLs at INFO, and Telegram URLs carry the bot token.
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    _ENABLED = True
    return True


def classify_event(event_type: str, payload: dict[str, Any]) -> str | None:
    """Return a Sentry level for run-log entries that deserve attention, else None."""
    if event_type == "restart":
        return "error"
    if payload.get("ok") is False or payload.get("error"):
        return "error"
    if payload.get("grounding_ok") is False or payload.get("doctor_ok") is False:
        return "error"
    if event_type == "report" and payload.get("delivered") is False and payload.get("delivery_status") != "skipped_unconfigured":
        # A report that did not reach Telegram is a failed morning, even if it was written.
        return "error"
    if payload.get("degraded"):
        # The step was skipped on purpose (bad upstream answer); the loop carried on.
        return "warning"
    if payload.get("transient_error"):
        # Recovered on retry: the data was collected, but the upstream blip is a
        # real signal and must stay visible, one level below a failed collection.
        return "warning"
    if payload.get("disk_warning") is True:
        return "warning"
    if event_type == "incident_draft":
        return "warning"
    if event_type == "verifier" and str(payload.get("verdict", "")).lower() in {"blocked", "corrected", "error", "unparsed"}:
        return "warning"
    if event_type == "memory_consolidate":
        # A daily maintenance cycle that ran (OK, ALREADY_CONSOLIDATED, or NO_RECENT_ROLLOUT
        # on a day with nothing to merge) is routine and stays in the run log and on the
        # status page; as an info event it reopened the same issue every morning.
        return None if payload.get("ok") else "warning"
    if event_type == "supervisor_start":
        # A start after a recorded SIGTERM stop is a planned deploy and stays in the run log and
        # on the status page. A start after an exit that recorded nothing is a crash, an OOM
        # kill or a power loss.
        return "warning" if payload.get("previous_exit") == "unclean" else None
    if event_type == "supervisor_stop":
        return None
    if event_type == "kill_switch_audit":
        return "info"
    return None


def report_event(event_type: str, payload: dict[str, Any]) -> bool:
    """Send a run-log entry to Sentry when it is not a plain success. Returns True if sent."""
    level = classify_event(event_type, payload)
    if level is None or not _ENABLED or sentry_sdk is None:
        return False
    source = str(payload.get("source") or "")
    transient = payload.get("transient_error")
    detail = payload.get("error") or (f"recovered after retry: {transient}" if transient else "") or (f"skipped: {payload['degraded']}" if payload.get("degraded") else "") or payload.get("reason") or payload.get("reason_code") or payload.get("verdict") or ""
    message = f"{event_type}{f' [{source}]' if source else ''}{f': {detail}' if detail else ''}"
    with sentry_sdk.new_scope() as scope:
        scope.set_tag("event_type", event_type)
        if source:
            scope.set_tag("source", source)
        scope.set_context("run_log", {k: payload[k] for k in _SAFE_FIELDS if k in payload})
        scope.fingerprint = ["night-shift", event_type, source, str(payload.get("error") or payload.get("reason_code") or ""), "retried" if transient else ""]
        sentry_sdk.capture_message(message[:300], level=level)
    return True


def capture_handled(exc: BaseException, where: str, *, level: str = "warning") -> None:
    """Report an exception that the code caught and handled (fallback paths). No-op without a DSN."""
    if not _ENABLED or sentry_sdk is None:
        return
    with sentry_sdk.new_scope() as scope:
        scope.set_tag("caught_at", where)
        scope.set_level(level)
        # One issue per catch site and error type. Grouped by stack trace, a first try that the
        # retry recovered and a retry that also failed landed in the same issue, so while that
        # issue was open a real failure sent no alert.
        scope.fingerprint = ["night-shift", "handled", where, type(exc).__name__]
        sentry_sdk.capture_exception(exc)


def capture_problem(message: str, where: str, *, level: str = "error") -> None:
    """Report a failure that raised no exception (an HTTP error status, an API refusal)."""
    if not _ENABLED or sentry_sdk is None:
        return
    with sentry_sdk.new_scope() as scope:
        scope.set_tag("caught_at", where)
        scope.fingerprint = ["night-shift", "problem", where, message[:120]]
        sentry_sdk.capture_message(message[:300], level=level)
