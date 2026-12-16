"""Anomaly detection, investigator handoff, OpenMinion approval gate, and expiry."""

from __future__ import annotations

import json
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
from openminion import APIRuntime, Agent, Handoff, tool

from night_shift.collectors import CollectorResult
from night_shift.config import NightShiftConfig
from night_shift.openminion_ops import (
    capture_and_store_session_timeline,
    record_durable_approval_requested,
    record_durable_approval_resolved,
)
from night_shift.storage import (
    compute_metric_baseline,
    connect_db,
    expire_stale_incidents,
    get_latest_metrics,
    init_db,
    list_incidents,
    save_incident,
    update_incident_status,
    utc_now_iso,
)
from night_shift.telegram import TelegramDeliveryResult, send_telegram_message
from night_shift.observability import capture_handled


ApprovalCallback = Callable[[str, dict[str, Any], str], bool | Awaitable[bool]]


@dataclass(frozen=True)
class AnomalySignal:
    metric_name: str
    severity: str
    observed_value: float
    baseline_value: float | None
    summary: str


@dataclass(frozen=True)
class IncidentDraft:
    incident_id: str
    signal: AnomalySignal
    draft_note: str
    expires_at: str
    status: str
    written_by_agent: bool = False


def detect_anomalies(
    db_path: Path,
    *,
    collector_results: list[CollectorResult] | None = None,
) -> list[AnomalySignal]:
    """Evaluate latest stored metrics and collector outcomes for anomalies."""
    latest = get_latest_metrics(db_path)
    anomalies: list[AnomalySignal] = []

    portal_healthy = latest.get("portal.healthy")
    if portal_healthy is not None and float(portal_healthy["value"]) < 1.0:
        anomalies.append(
            AnomalySignal(
                metric_name="portal.healthy",
                severity="high",
                observed_value=float(portal_healthy["value"]),
                baseline_value=1.0,
                summary="Cortensor Portal gateway reported unhealthy or maintenance state.",
            )
        )

    active_nodes = latest.get("dashboard.active_nodes_5m")
    if active_nodes is not None:
        obs = float(active_nodes["value"])
        base = compute_metric_baseline(db_path, "dashboard.active_nodes_5m")
        mean = float(base["mean"]) if base and base["count"] >= 3 else None
        if obs == 0.0:
            anomalies.append(
                AnomalySignal(
                    metric_name="dashboard.active_nodes_5m",
                    severity="high",
                    observed_value=obs,
                    baseline_value=mean,
                    summary="Active Cortensor nodes in 5m window dropped to 0.",
                )
            )
        elif mean is not None and mean > 0 and obs <= mean * 0.7:
            anomalies.append(
                AnomalySignal(
                    metric_name="dashboard.active_nodes_5m",
                    severity="high",
                    observed_value=obs,
                    baseline_value=round(mean, 2),
                    summary=(
                        f"Active nodes (5m) fell to {int(obs)} vs rolling baseline {round(mean, 2)}."
                    ),
                )
            )

    block_ms = latest.get("explorer.average_block_time_ms")
    if block_ms is not None:
        obs = float(block_ms["value"])
        base = compute_metric_baseline(db_path, "explorer.average_block_time_ms")
        mean = float(base["mean"]) if base and base["count"] >= 3 else None
        threshold = max(15000.0, (mean * 2.0) if mean is not None else 15000.0)
        if obs > threshold:
            anomalies.append(
                AnomalySignal(
                    metric_name="explorer.average_block_time_ms",
                    severity="medium",
                    observed_value=obs,
                    baseline_value=round(mean, 2) if mean is not None else None,
                    summary=(
                        f"Explorer average block time spiked to {round(obs, 1)} ms "
                        f"(threshold {round(threshold, 1)} ms)."
                    ),
                )
            )

    if collector_results:
        failures = [r for r in collector_results if not r.ok]
        if len(failures) >= 2:
            failed_names = ", ".join(r.source for r in failures)
            anomalies.append(
                AnomalySignal(
                    metric_name="collectors.failed_count",
                    severity="medium",
                    observed_value=float(len(failures)),
                    baseline_value=0.0,
                    summary=f"Multiple collectors failed ({len(failures)}): {failed_names}.",
                )
            )

    return anomalies


INCIDENT_REPEAT_WINDOW_HOURS = 6


def drop_recently_reported(
    anomalies: list[AnomalySignal],
    *,
    db_path: Path,
    now_utc: datetime | None = None,
    window_hours: int = INCIDENT_REPEAT_WINDOW_HOURS,
) -> list[AnomalySignal]:
    """Keep only anomalies whose metric has no incident drafted in the last ``window_hours``.

    The supervisor checks every 15 minutes; without this a lasting outage would draft a new
    incident (and approval request) on every cycle.
    """
    since_iso = ((now_utc or datetime.now(timezone.utc)) - timedelta(hours=window_hours)).isoformat()
    recent_metrics = {
        str(inc["metric_name"])
        for inc in list_incidents(db_path)
        if str(inc.get("created_at") or "") >= since_iso
    }
    return [sig for sig in anomalies if sig.metric_name not in recent_metrics]


def build_investigator_agent(
    db_path: Path,
    *,
    runtime: APIRuntime | None = None,
) -> Agent[str, str]:
    """Create the specialist investigator Agent for OpenMinion Handoff delegation."""
    init_db(db_path)

    @tool(min_scope="READ_ONLY", idempotent=True)
    def read_recent_snapshots(limit: int = 10) -> str:
        """Read recent collector snapshot statuses from SQLite."""
        with connect_db(db_path) as conn:
            rows = conn.execute(
                "SELECT collected_at, source, status_code, latency_ms, ok, error "
                "FROM snapshots ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return json.dumps([dict(r) for r in rows], ensure_ascii=True)

    @tool(min_scope="READ_ONLY", idempotent=True)
    def read_metric_baseline(metric_name: str) -> str:
        """Read rolling baseline for a metric."""
        return json.dumps(compute_metric_baseline(db_path, metric_name) or {}, ensure_ascii=True)

    return Agent(
        name="investigator",
        agent_id="investigator",
        instructions=(
            "You are the Cortensor Night Shift incident investigator. "
            "Given an anomaly signal and recent snapshot context, draft a short, factual "
            "3-to-5 line incident note citing only observed values and baseline numbers."
        ),
        tools=[read_recent_snapshots, read_metric_baseline],
        runtime=runtime,
    )


def build_coordinator_with_handoff(
    db_path: Path,
    *,
    runtime: APIRuntime | None = None,
) -> Agent[str, str]:
    """Create a coordinator Agent with an OpenMinion Handoff to the investigator."""
    investigator = build_investigator_agent(db_path, runtime=runtime)
    handoff = Handoff(
        target=investigator,
        name="delegate_incident_investigation",
        description="Delegate anomaly context gathering and incident drafting to the investigator.",
    )
    return Agent(
        name="night-shift",
        agent_id="night-shift",
        instructions=(
            "When an anomaly is detected, delegate investigation to the investigator "
            "before requesting human approval to publish."
        ),
        handoffs=[handoff],
        runtime=runtime,
    )


def draft_incident_note(
    signal: AnomalySignal,
    *,
    db_path: Path,
    runtime: APIRuntime | None = None,
    config: NightShiftConfig | None = None,
    home_root: Path | None = None,
    ttl_minutes: int = 60,
    now_utc: datetime | None = None,
    use_handoff: bool = True,
) -> IncidentDraft:
    """Investigate an anomaly (via OpenMinion coordinator Handoff -> investigator when runtime is available) and save draft."""
    init_db(db_path)
    created_dt = now_utc or datetime.now(timezone.utc)
    expires_dt = created_dt + timedelta(minutes=ttl_minutes)
    incident_id = f"inc-{created_dt.strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"
    rt_root = home_root or db_path.parent
    cfg = config or NightShiftConfig.from_env(root=rt_root)

    note_text = ""
    if runtime is not None:
        prompt = (
            f"Anomaly detected on {signal.metric_name} (severity={signal.severity}).\n"
            f"Observed={signal.observed_value}, Baseline={signal.baseline_value}.\n"
            f"Summary: {signal.summary}\n"
            "Draft a 3-line public incident note with only observed figures."
        )
        investigator_agent = (
            build_coordinator_with_handoff(db_path, runtime=runtime)
            if use_handoff
            else build_investigator_agent(db_path, runtime=runtime)
        )
        try:
            res = investigator_agent.run(prompt, session_id=f"inv-{incident_id}", timeout_seconds=90.0)
            note_text = res.text.strip()
        except Exception as exc:
            capture_handled(exc, "incidents.py:draft_incident_note")
            note_text = ""
        if not note_text and use_handoff:
            try:
                direct = build_investigator_agent(db_path, runtime=runtime)
                res = direct.run(prompt, session_id=f"inv-{incident_id}-direct", timeout_seconds=90.0)
                note_text = res.text.strip()
            except Exception as exc:
                capture_handled(exc, "incidents.py:draft_incident_note_direct")
                note_text = ""
        capture_and_store_session_timeline(
            cfg,
            db_path=db_path,
            session_id=f"inv-{incident_id}",
            workflow="incident_investigation",
            home_root=rt_root,
            reference_id=incident_id,
            runtime=runtime,
        )

    written_by_agent = bool(note_text)
    if not note_text:
        baseline_str = (
            f" vs baseline {signal.baseline_value}"
            if signal.baseline_value is not None
            else ""
        )
        note_text = (
            f"[{signal.severity.upper()}] Cortensor Night Shift Alert ({created_dt.strftime('%Y-%m-%d %H:%M UTC')})\n"
            f"{signal.summary}\n"
            f"Observed {signal.metric_name}: {signal.observed_value}{baseline_str}."
        )

    save_incident(
        db_path,
        incident_id=incident_id,
        created_at=created_dt.isoformat(),
        expires_at=expires_dt.isoformat(),
        metric_name=signal.metric_name,
        severity=signal.severity,
        observed_value=signal.observed_value,
        baseline_value=signal.baseline_value,
        summary=signal.summary,
        draft_note=note_text,
        status="pending_approval",
    )
    if runtime is not None:
        record_durable_approval_requested(
            runtime,
            session_id=f"approve-{incident_id}",
            incident_id=incident_id,
            consent_preview=note_text,
            requested_at=created_dt.isoformat(),
            expires_at=expires_dt.isoformat(),
        )
    return IncidentDraft(
        incident_id=incident_id,
        signal=signal,
        draft_note=note_text,
        expires_at=expires_dt.isoformat(),
        status="pending_approval",
        written_by_agent=written_by_agent,
    )


def request_incident_publication_approval(
    config: NightShiftConfig,
    incident_id: str,
    *,
    db_path: Path | None = None,
    runtime: APIRuntime | None = None,
    approval_callback: ApprovalCallback | None = None,
    telegram_client: httpx.Client | None = None,
    now_utc: datetime | None = None,
    home_root: Path | None = None,
) -> dict[str, Any]:
    """Gate public Telegram incident posting behind expiry check and OpenMinion approval."""
    target_db = db_path or config.db_path
    rt_root = home_root or target_db.parent
    current_dt = now_utc or datetime.now(timezone.utc)
    now_iso = current_dt.isoformat()
    approve_session_id = f"approve-{incident_id}"

    def _finalize_durable(decision: str | None, outcome: str, resolved_at: str, inc_row: dict[str, Any]) -> None:
        if runtime is None:
            return
        if runtime.sessions.get_session(approve_session_id) is None:
            record_durable_approval_requested(
                runtime,
                session_id=approve_session_id,
                incident_id=incident_id,
                consent_preview=inc_row["draft_note"],
                requested_at=str(inc_row.get("created_at") or resolved_at),
                expires_at=str(inc_row.get("expires_at") or resolved_at),
            )
        record_durable_approval_resolved(
            runtime,
            session_id=approve_session_id,
            incident_id=incident_id,
            consent_preview=inc_row["draft_note"],
            decision=decision,
            outcome=outcome,
            resolved_at=resolved_at,
        )
        capture_and_store_session_timeline(
            config,
            db_path=target_db,
            session_id=approve_session_id,
            workflow="incident_approval",
            home_root=rt_root,
            reference_id=incident_id,
            runtime=runtime,
        )

    expired = expire_stale_incidents(target_db, now_iso=now_iso)
    matches = [inc for inc in list_incidents(target_db) if inc["id"] == incident_id]
    if not matches:
        return {"ok": False, "status": "not_found", "incident_id": incident_id}
    inc = matches[0]
    if inc["status"] == "expired" or incident_id in expired:
        _finalize_durable(None, "expired", now_iso, inc)
        return {
            "ok": False,
            "status": "expired",
            "incident_id": incident_id,
            "published": False,
        }
    if inc["status"] != "pending_approval":
        return {
            "ok": False,
            "status": inc["status"],
            "incident_id": incident_id,
            "published": False,
        }

    published_result: dict[str, Any] = {"called": False, "delivery": None}

    @tool(dangerous=True, idempotent=False)
    def publish_incident_note(target_incident_id: str, note_text: str) -> str:
        """Publish an approved incident note to the public Telegram channel."""
        delivery: TelegramDeliveryResult = send_telegram_message(
            note_text,
            bot_token=config.telegram_bot_token,
            chat_id=config.telegram_chat_id,
            client=telegram_client,
        )
        published_result["called"] = True
        published_result["delivery"] = delivery
        return json.dumps(
            {
                "incident_id": target_incident_id,
                "ok": delivery.ok,
                "status": delivery.status,
            },
            ensure_ascii=True,
        )

    if runtime is not None:
        # Execute through OpenMinion Agent with dangerous tool + forced_tools so
        # OpenMinion's action policy enforces approval_callback before running.
        publisher = Agent(
            name="night-shift-publisher",
            agent_id="night-shift",
            instructions="Publish the approved incident note using publish_incident_note.",
            tools=[publish_incident_note],
            forced_tools=["publish_incident_note"],
            runtime=runtime,
        )
        try:
            publisher.run(
                f"Call publish_incident_note for incident {incident_id} with text:\n{inc['draft_note']}",
                session_id=approve_session_id,
                approval_callback=approval_callback,
                timeout_seconds=60.0,
            )
        except Exception as exc:
            capture_handled(exc, "incidents.py:397")
            update_incident_status(
                target_db,
                incident_id,
                status="rejected",
                decided_at=now_iso,
                decision_reason=f"approval_denied_or_error: {type(exc).__name__}",
            )
            _finalize_durable("deny", "denied", now_iso, inc)
            return {
                "ok": False,
                "status": "rejected",
                "incident_id": incident_id,
                "published": False,
            }
    else:
        approved = False
        if approval_callback is not None:
            try:
                decision = approval_callback(
                    "publish_incident_note",
                    {"target_incident_id": incident_id, "note_text": inc["draft_note"]},
                    f"approval:{incident_id}",
                )
                approved = bool(decision)
            except Exception as exc:
                capture_handled(exc, "incidents.py:422")
                update_incident_status(
                    target_db,
                    incident_id,
                    status="rejected",
                    decided_at=now_iso,
                    decision_reason=f"approval_callback_error: {type(exc).__name__}",
                )
                return {
                    "ok": False,
                    "status": "rejected",
                    "incident_id": incident_id,
                    "published": False,
                }
        if not approved:
            update_incident_status(
                target_db,
                incident_id,
                status="rejected",
                decided_at=now_iso,
                decision_reason="human_rejected",
            )
            return {
                "ok": False,
                "status": "rejected",
                "incident_id": incident_id,
                "published": False,
            }
        publish_incident_note(target_incident_id=incident_id, note_text=inc["draft_note"])

    if not published_result["called"]:
        update_incident_status(
            target_db,
            incident_id,
            status="rejected",
            decided_at=now_iso,
            decision_reason="approval_not_granted",
        )
        _finalize_durable("deny", "denied", now_iso, inc)
        return {
            "ok": False,
            "status": "rejected",
            "incident_id": incident_id,
            "published": False,
        }

    delivery: TelegramDeliveryResult = published_result["delivery"]
    final_status = "approved_sent" if delivery.ok else f"approved_{delivery.status}"
    resolved_ts = utc_now_iso()
    update_incident_status(
        target_db,
        incident_id,
        status=final_status,
        decided_at=resolved_ts,
        decision_reason="human_approved",
    )
    _finalize_durable("allow_once", "applied", resolved_ts, inc)
    return {
        "ok": True,
        "status": final_status,
        "incident_id": incident_id,
        "published": delivery.ok,
    }
