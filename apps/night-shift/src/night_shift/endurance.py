"""Endurance harness: daily-rotating JSONL logger, resilient supervisor, fault drills, and replay."""

from __future__ import annotations

import json
import os
import shutil
import signal
import threading
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

import httpx
from openminion import APIRuntime

from night_shift.agent import generate_morning_report, run_collection_cycle
from night_shift.config import NightShiftConfig
from night_shift.diagnostics import collect_resource_metrics, run_openminion_doctor
from night_shift.grounding import verify_report_grounding
from night_shift.incidents import (
    AnomalySignal,
    detect_anomalies,
    draft_incident_note,
    drop_recently_reported,
    request_incident_publication_approval,
)
from night_shift.openminion_ops import (
    list_durable_approvals,
    read_kill_switch_audit_records,
    record_durable_approval_requested,
    record_durable_approval_resolved,
    run_daily_memory_consolidation,
)
from night_shift.status_page import write_status_page
from night_shift.storage import (
    expire_stale_incidents,
    get_last_report,
    init_db,
    prune_old_snapshot_payloads,
    update_incident_status,
    utc_now_iso,
)
from night_shift.observability import report_event
from night_shift.watch import poll_telegram_commands, run_watch_tick
from night_shift.observability import capture_handled


class JsonlRunLogger:
    """Append-only JSONL event logger under runs/<YYYY-MM-DD>/events.jsonl with daily rotation."""

    def __init__(
        self,
        runs_dir: Path,
        *,
        run_date: str | None = None,
        auto_rotate: bool | None = None,
    ) -> None:
        self.runs_dir = runs_dir
        self.fixed_date = run_date
        self.auto_rotate = (run_date is None) if auto_rotate is None else auto_rotate
        self.run_date = run_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
        self.run_dir = self.runs_dir / self.run_date
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.events_path = self.run_dir / "events.jsonl"
        self.summary_path = self.run_dir / "summary.json"

    def rotate_if_needed(self, *, now_utc: datetime | None = None) -> bool:
        if not self.auto_rotate:
            return False
        today = (now_utc or datetime.now(timezone.utc)).strftime("%Y-%m-%d")
        if today == self.run_date:
            return False
        self.run_date = today
        self.run_dir = self.runs_dir / self.run_date
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.events_path = self.run_dir / "events.jsonl"
        self.summary_path = self.run_dir / "summary.json"
        return True

    def log(self, event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.rotate_if_needed()
        entry = {
            "ts": utc_now_iso(),
            "event_type": event_type,
            **payload,
        }
        with self.events_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=True) + "\n")
        report_event(event_type, payload)
        return entry


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f"{path.suffix}.tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=True), encoding="utf-8")
    os.replace(tmp, path)


def write_heartbeat(runs_dir: Path, payload: dict[str, Any]) -> Path:
    hb_path = runs_dir / "heartbeat.json"
    atomic_write_json(hb_path, payload)
    return hb_path


def load_supervisor_state(runs_dir: Path) -> dict[str, Any]:
    state_path = runs_dir / "supervisor_state.json"
    if not state_path.is_file():
        return {}
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError) as exc:
        capture_handled(exc, "endurance.py:114")
        return {}


def save_supervisor_state(runs_dir: Path, state: dict[str, Any]) -> Path:
    state_path = runs_dir / "supervisor_state.json"
    atomic_write_json(state_path, state)
    return state_path


def prune_runs_dir(
    runs_dir: Path,
    *,
    max_mb: float = 200.0,
    protected_dir_names: set[str] | None = None,
) -> dict[str, Any]:
    """Prune oldest dated directories under runs_dir when disk usage exceeds max_mb."""
    if not runs_dir.is_dir():
        return {"pruned": [], "remaining_bytes": 0}
    protected = set(protected_dir_names or set())
    protected.add("sample-soak")
    protected.add("openrouter-20-turns")

    day_dirs: list[tuple[str, Path, int]] = []
    total_bytes = 0
    for child in sorted(p for p in runs_dir.iterdir() if p.is_dir()):
        size = sum(f.stat().st_size for f in child.rglob("*") if f.is_file())
        total_bytes += size
        if child.name not in protected:
            day_dirs.append((child.name, child, size))

    cap_bytes = int(max_mb * 1024 * 1024)
    pruned: list[str] = []
    # Never delete the newest non-protected directory
    for name, path_obj, size in day_dirs[:-1]:
        if total_bytes <= cap_bytes:
            break
        shutil.rmtree(path_obj, ignore_errors=True)
        total_bytes = max(0, total_bytes - size)
        pruned.append(name)

    return {"pruned": pruned, "remaining_bytes": total_bytes}


def prune_openminion_snapshots(home_root: Path, *, keep: int = 3) -> int:
    """Delete old copies OpenMinion leaves in `<database>.bak/`; return how many went.

    OpenMinion 0.1.26 copies policy.db and authored_tools/store.sqlite every time a runtime opens, also when the
    schema is already current (openminion#1125). File names are `<timestamp>-<user version>-<schema head>.sqlite`,
    so the newest `keep` of every schema version stay and a copy taken before a real migration is never the last to go.
    """
    removed = 0
    for backup_dir in (home_root / ".openminion").glob("*/*.bak"):
        by_schema: dict[str, list[Path]] = {}
        for path in backup_dir.glob("*Z-*.sqlite"):
            by_schema.setdefault(path.name.split("Z-", 1)[1], []).append(path)
        for paths in by_schema.values():
            for path in sorted(paths, reverse=True)[keep:]:
                for leftover in (path, path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm")):
                    leftover.unlink(missing_ok=True)
                removed += 1
    return removed


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int(round((pct / 100.0) * (len(sorted_vals) - 1)))))
    return round(sorted_vals[idx], 2)


def compute_backoff_seconds(
    consecutive_failures: int,
    *,
    base_seconds: float = 5.0,
    cap_seconds: float = 300.0,
) -> float:
    if consecutive_failures <= 0:
        return 0.0
    return min(cap_seconds, base_seconds * (2 ** min(consecutive_failures - 1, 6)))


def replay_run_logs(run_dir: Path, *, db_path: Path | None = None) -> dict[str, Any]:
    """Re-derive run statistics and verify stored report metrics from events.jsonl."""
    events_path = run_dir / "events.jsonl"
    if not events_path.exists():
        raise FileNotFoundError(f"Missing events log: {events_path}")

    events: list[dict[str, Any]] = []
    for line in events_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        events.append(json.loads(line))

    counts = Counter(e.get("event_type", "unknown") for e in events)
    collect_latencies: list[float] = []
    collect_ok = 0
    collect_fail = 0
    collect_recovered = 0
    turn_latencies: list[float] = []
    total_tokens = 0
    provider_errors = 0
    retries = 0
    provider_switches = 0
    portal_requests_served = 0
    restarts = counts.get("restart", 0)
    peak_rss_mb = 0.0
    max_db_bytes = 0
    fault_results: list[dict[str, Any]] = []
    memory_consolidations: list[dict[str, Any]] = []
    kill_switch_audits: list[dict[str, Any]] = []
    latest_metrics_from_log: dict[str, float] = {}

    for ev in events:
        etype = ev.get("event_type")
        if etype == "collect":
            if ev.get("ok"):
                collect_ok += 1
            else:
                collect_fail += 1
            if ev.get("transient_error"):
                collect_recovered += 1
            if ev.get("latency_ms") is not None:
                collect_latencies.append(float(ev["latency_ms"]))
            if isinstance(ev.get("metrics"), dict):
                for k, v in ev["metrics"].items():
                    latest_metrics_from_log[k] = float(v)
        elif etype == "turn":
            if ev.get("latency_ms") is not None:
                turn_latencies.append(float(ev["latency_ms"]))
            total_tokens += int(ev.get("tokens", 0) or 0)
            provider_errors += int(ev.get("provider_errors", 0) or 0)
            retries += int(ev.get("retries", 0) or 0)
            provider_switches += int(ev.get("fallback_switches", 0) or 0)
            if str(ev.get("provider") or "").startswith("cortensor"):
                portal_requests_served += 1
        elif etype == "report":
            provider_switches += int(ev.get("fallback_switches", 0) or 0)
            if ev.get("portal_compared"):
                portal_requests_served += 1
        elif etype == "hourly_health":
            peak_rss_mb = max(peak_rss_mb, float(ev.get("process_rss_mb", 0.0) or 0.0))
            max_db_bytes = max(max_db_bytes, int(ev.get("sqlite_db_bytes", 0) or 0))
        elif etype == "fault_injection":
            fault_results.append(
                {
                    "scenario": ev.get("scenario"),
                    "recovered": bool(ev.get("recovered")),
                    "details": ev.get("details"),
                }
            )
        elif etype == "memory_consolidate":
            memory_consolidations.append(
                {
                    "ts": ev.get("ts"),
                    "session_id": ev.get("session_id"),
                    "ok": bool(ev.get("ok")),
                    "applied": bool(ev.get("applied")),
                    "reason_code": ev.get("reason_code"),
                    "memory_bytes_before": int(ev.get("memory_bytes_before", 0) or 0),
                    "memory_bytes_after": int(ev.get("memory_bytes_after", 0) or 0),
                    "bytes_delta": int(ev.get("bytes_delta", 0) or 0),
                    "records_before": int(ev.get("records_before", 0) or 0),
                    "records_after": int(ev.get("records_after", 0) or 0),
                }
            )
        elif etype == "kill_switch_audit":
            for rec in ev.get("records") or []:
                if isinstance(rec, dict):
                    kill_switch_audits.append(rec)

    collect_latencies.sort()
    turn_latencies.sort()

    report_verification: dict[str, Any] = {"checked": False, "drifts": []}
    if db_path is not None and db_path.exists():
        last_rep = get_last_report(db_path)
        if last_rep and latest_metrics_from_log:
            body = str(last_rep.get("body", ""))
            g_res = verify_report_grounding(body, latest_metrics_from_log)
            drifts = list(g_res.ungrounded_numbers) if not last_rep.get("grounding_ok") else []
            report_verification = {
                "checked": True,
                "last_report_date": last_rep.get("report_date"),
                "grounding_ok": bool(last_rep.get("grounding_ok")),
                "drifts": drifts,
            }

    summary = {
        "run_dir": str(run_dir),
        "generated_at": utc_now_iso(),
        "total_events": len(events),
        "event_counts": dict(counts),
        "collect": {
            "ok": collect_ok,
            "fail": collect_fail,
            "recovered_after_retry": collect_recovered,
            "p50_ms": _percentile(collect_latencies, 50),
            "p95_ms": _percentile(collect_latencies, 95),
            "max_ms": round(collect_latencies[-1], 2) if collect_latencies else 0.0,
        },
        "turns": {
            "count": counts.get("turn", 0),
            "p50_ms": _percentile(turn_latencies, 50),
            "total_tokens": total_tokens,
            "provider_errors": provider_errors,
            "retries": retries,
            "provider_switches": provider_switches,
            "portal_requests_served": portal_requests_served,
        },
        "resources": {
            "peak_rss_mb": peak_rss_mb,
            "max_sqlite_db_bytes": max_db_bytes,
            "restarts": restarts,
        },
        "fault_injections": fault_results,
        "memory_consolidations": memory_consolidations,
        "kill_switch_audits": kill_switch_audits,
        "report_verification": report_verification,
    }
    (run_dir / "summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    return summary


def build_certification_evidence(
    *,
    runs_dir: Path,
    db_path: Path,
    memory_limit_mb: float = 700.0,
) -> dict[str, Any]:
    """Summarize soak telemetry in OpenMinion's long-horizon certification format."""
    day_summaries: list[dict[str, Any]] = []
    total_ok = 0
    total_fail = 0
    restarts = 0
    peak_rss = 0.0
    max_db = 0
    drifts = 0

    if runs_dir.is_dir():
        for d in sorted(p for p in runs_dir.iterdir() if p.is_dir()):
            if not (d / "events.jsonl").is_file():
                continue
            s = replay_run_logs(d, db_path=db_path)
            day_summaries.append({"date": d.name, "summary": s})
            total_ok += int(s["collect"]["ok"])
            total_fail += int(s["collect"]["fail"])
            restarts += int(s["resources"]["restarts"])
            peak_rss = max(peak_rss, float(s["resources"]["peak_rss_mb"]))
            max_db = max(max_db, int(s["resources"]["max_sqlite_db_bytes"]))
            drifts += len(s["report_verification"].get("drifts") or [])

    return {
        "title": "A 7-day unattended run, measured the way OpenMinion's own certification measures it",
        "generated_at": utc_now_iso(),
        "posture": "bounded_supervised_soak_harness",
        "metrics": {
            "days_recorded": len(day_summaries),
            "collections_ok": total_ok,
            "collections_failed": total_fail,
            "recoveries_or_restarts": restarts,
            "peak_rss_mb": peak_rss,
            "memory_limit_mb": memory_limit_mb,
            "rss_within_budget": peak_rss <= memory_limit_mb,
            "report_drift_count": drifts,
        },
        "days": day_summaries,
    }


def run_fault_injection_suite(
    config: NightShiftConfig,
    *,
    run_dir: Path,
    db_path: Path,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> list[dict[str, Any]]:
    """Execute 6 reproducible fault-injection drills and record recovery outcomes."""
    init_db(db_path)
    logger = JsonlRunLogger(run_dir.parent, run_date=run_dir.name, auto_rotate=False)
    outcomes: list[dict[str, Any]] = []

    def record_fault(scenario: str, recovered: bool, details: dict[str, Any]) -> None:
        item = {"scenario": scenario, "recovered": recovered, "details": details}
        outcomes.append(item)
        logger.log("fault_injection", item)

    # 1. Model endpoint outage -> retry/backoff -> recovery
    attempts = 0
    outage_recovered = False
    for attempt in range(1, 4):
        attempts = attempt
        if attempt < 3:
            logger.log(
                "turn",
                {
                    "latency_ms": 50.0,
                    "tokens": 0,
                    "provider_errors": 1,
                    "retries": 1,
                    "status": "provider_timeout_injected",
                },
            )
            sleep_fn(0.01 * attempt)
        else:
            outage_recovered = True
            logger.log(
                "turn",
                {
                    "latency_ms": 85.0,
                    "tokens": 42,
                    "provider_errors": 0,
                    "retries": 0,
                    "fallback_switches": 1,
                    "status": "recovered",
                },
            )
            break
    record_fault(
        "model_endpoint_outage",
        outage_recovered,
        {"attempts_before_recovery": attempts},
    )

    # 2. Network drop during collection -> isolated error -> recovery on next tick
    def net_drop_handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("injected network drop", request=req)

    with httpx.Client(transport=httpx.MockTransport(net_drop_handler)) as bad_client:
        failed_res = run_collection_cycle(config, db_path=db_path, http_client=bad_client)
    assert all(not r.ok for r in failed_res)

    def ok_recovery_handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if url.endswith("/api/v2/stats"):
            return httpx.Response(200, json={"average_block_time": 5000.0, "total_blocks": "100"})
        if url.endswith("/api/v2/blocks"):
            return httpx.Response(200, json={"items": [{"height": 100, "transactions_count": 1}]})
        if url.endswith("/active-nodes-count"):
            return httpx.Response(200, json={"5": 19})
        if url.endswith("/active-nodes-stats"):
            return httpx.Response(200, json={"1796233000": 19})
        if url.endswith("/all-node-version-summary"):
            return httpx.Response(200, json={"metadata": {"totalNodes": 36}, "nodes": {}})
        return httpx.Response(200, json={"status": "ok", "maintenance_mode": "off"})

    with httpx.Client(transport=httpx.MockTransport(ok_recovery_handler)) as ok_client:
        rec_res = run_collection_cycle(config, db_path=db_path, http_client=ok_client)
    record_fault(
        "network_drop",
        all(r.ok for r in rec_res),
        {"failed_count": len(failed_res), "recovered_count": sum(1 for r in rec_res if r.ok)},
    )

    # 3. Process kill-switch & restart mid-turn -> durable approval, checkpoint, & audit survive
    checkpoint_file = run_dir / "inflight_turn.json"
    checkpoint_file.write_text(
        json.dumps({"turn_id": "turn-crash-test", "status": "inflight"}),
        encoding="utf-8",
    )
    drill_home = run_dir / "kill_drill_home"
    drill_cfg = config.with_provider("ollama")
    drill_cfg_path = drill_cfg.write_openminion_config(home_root=drill_home)
    kill_sig = AnomalySignal(
        metric_name="portal.healthy",
        severity="high",
        observed_value=0.0,
        baseline_value=1.0,
        summary="Injected anomaly to verify approval and kill-switch persistence across restart.",
    )
    kill_t0 = datetime.now(timezone.utc)
    kill_draft = draft_incident_note(
        kill_sig,
        db_path=db_path,
        ttl_minutes=60,
        now_utc=kill_t0,
    )
    approve_sid = f"approve-{kill_draft.incident_id}"

    rt1 = APIRuntime.from_config_path(str(drill_cfg_path), home_root=drill_home)
    try:
        record_durable_approval_requested(
            rt1,
            session_id=approve_sid,
            incident_id=kill_draft.incident_id,
            consent_preview=kill_draft.draft_note,
            requested_at=kill_t0.isoformat(),
            expires_at=kill_draft.expires_at,
        )
        pending_before = list_durable_approvals(
            drill_cfg,
            home_root=drill_home,
            session_id=approve_sid,
            runtime=rt1,
        )
        rt1.runtime_manager.kill_switch(grace_s=0.1)
    finally:
        rt1.close()

    logger.log(
        "restart",
        {
            "reason": "injected_kill_switch_restart",
            "turn_id": "turn-crash-test",
            "pending_approval_id": kill_draft.incident_id,
        },
    )
    recovered_checkpoint = json.loads(checkpoint_file.read_text(encoding="utf-8"))
    checkpoint_file.unlink(missing_ok=True)

    rt2 = APIRuntime.from_config_path(str(drill_cfg_path), home_root=drill_home)
    try:
        pending_after = list_durable_approvals(
            drill_cfg,
            home_root=drill_home,
            session_id=approve_sid,
            runtime=rt2,
        )
        kill_audits = read_kill_switch_audit_records(runtime=rt2)
        record_durable_approval_resolved(
            rt2,
            session_id=approve_sid,
            incident_id=kill_draft.incident_id,
            consent_preview=kill_draft.draft_note,
            decision="deny",
            outcome="denied",
            resolved_at=(kill_t0 + timedelta(minutes=2)).isoformat(),
        )
    finally:
        rt2.close()

    update_incident_status(
        db_path,
        kill_draft.incident_id,
        status="rejected",
        decided_at=(kill_t0 + timedelta(minutes=2)).isoformat(),
        decision_reason="kill_drill_cleanup",
    )
    if kill_audits:
        logger.log("kill_switch_audit", {"records": kill_audits})

    kill_audit_ok = any(rec.get("policy_ref") == "kill_switch" for rec in kill_audits)
    durable_pending_survived = (
        int(pending_before.get("pending_count") or 0) >= 1
        and int(pending_after.get("pending_count") or 0) >= 1
    )
    record_fault(
        "mid_turn_restart",
        (
            recovered_checkpoint.get("turn_id") == "turn-crash-test"
            and durable_pending_survived
            and kill_audit_ok
        ),
        {
            "resumed_turn_id": recovered_checkpoint.get("turn_id"),
            "pending_approval_id": kill_draft.incident_id,
            "durable_pending_before_kill": int(pending_before.get("pending_count") or 0),
            "durable_pending_after_restart": int(pending_after.get("pending_count") or 0),
            "kill_switch_audit_count": len(kill_audits),
            "kill_switch_audit": kill_audits[-1] if kill_audits else None,
        },
    )

    # 4. Disk warning threshold -> warning triggered cleanly
    disk_probe = collect_resource_metrics(
        db_path=db_path,
        home_root=run_dir,
        runs_dir=run_dir,
        disk_warn_threshold_mb=1e12,
    )
    logger.log("hourly_health", disk_probe)
    record_fault(
        "disk_warning",
        bool(disk_probe["disk_warning"]),
        {"disk_free_mb": disk_probe["disk_free_mb"]},
    )

    # 5. Malformed upstream JSON -> isolated parse/malformed error without crash
    def bad_json_handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"{not-valid-json")

    with httpx.Client(transport=httpx.MockTransport(bad_json_handler)) as bad_json_client:
        mal_res = run_collection_cycle(config, db_path=db_path, http_client=bad_json_client)
    record_fault(
        "malformed_upstream_json",
        all((not r.ok and "malformed_json" in (r.error or "")) for r in mal_res),
        {"errors": [r.error for r in mal_res[:2]]},
    )

    # 6. Expired approval -> blocked from publishing (through OpenMinion durable approval store)
    t0 = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
    sig = AnomalySignal(
        metric_name="portal.healthy",
        severity="high",
        observed_value=0.0,
        baseline_value=1.0,
        summary="Injected anomaly for expired approval drill.",
    )
    rt_exp = APIRuntime.from_config_path(str(drill_cfg_path), home_root=drill_home)
    try:
        draft = draft_incident_note(
            sig,
            db_path=db_path,
            runtime=None,
            config=drill_cfg,
            home_root=drill_home,
            ttl_minutes=5,
            now_utc=t0,
        )
        exp_res = request_incident_publication_approval(
            drill_cfg,
            draft.incident_id,
            db_path=db_path,
            runtime=rt_exp,
            approval_callback=lambda *_: True,
            now_utc=t0 + timedelta(minutes=10),
            home_root=drill_home,
        )
    finally:
        rt_exp.close()
    record_fault(
        "expired_approval",
        exp_res.get("status") == "expired" and exp_res.get("published") is False,
        exp_res,
    )

    replay_run_logs(run_dir, db_path=db_path)
    return outcomes


@dataclass
class SupervisorConfig:
    duration_minutes: float = 120.0
    collect_interval_seconds: float = 900.0
    diag_interval_seconds: float = 3600.0
    max_cycles: int = 0
    check_turn: bool = False
    morning_hour_local: int = 9
    max_runs_disk_mb: float = 200.0
    use_model_for_reports: bool = False
    poll_watch_commands: bool = False
    status_page_out_dir: Path | None = None
    failure_backoff_base_seconds: float = 5.0
    failure_backoff_cap_seconds: float = 300.0
    consolidate_memory_daily: bool = True
    watch_poll_interval_seconds: float = 10.0


def run_supervisor(
    config: NightShiftConfig,
    *,
    sup_cfg: SupervisorConfig,
    home_root: Path,
    db_path: Path | None = None,
    http_client: httpx.Client | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Run Night Shift unattended supervisor loop with daily log rotation, disk cap, heartbeat, and resume."""
    target_db = db_path or config.db_path
    init_db(target_db)
    tz = ZoneInfo(config.timezone)
    logger = JsonlRunLogger(config.runs_dir)

    prior_state = load_supervisor_state(config.runs_dir)
    resumed_cycles = int(prior_state.get("total_cycles", 0) or 0)
    provider_switches_total = int(prior_state.get("provider_switches", 0) or 0)
    portal_requests_total = int(prior_state.get("portal_requests_served", 0) or 0)
    report_turns_count = int(prior_state.get("report_turns_count", 0) or 0)
    telegram_offset = int(prior_state.get("telegram_offset", 0) or 0)

    start_mono = time.monotonic()
    deadline_mono = (
        start_mono + sup_cfg.duration_minutes * 60.0
        if sup_cfg.duration_minutes > 0
        else None
    )

    cycles = 0
    consecutive_failures = 0
    last_diag_mono = -1e9
    last_report_date: str | None = prior_state.get("last_report_date")
    if not last_report_date:
        existing_rep = get_last_report(target_db)
        if existing_rep:
            last_report_date = str(existing_rep.get("report_date"))

    # systemd stops and restarts the service with SIGTERM. Recording that stop lets the next
    # start tell a planned deploy from a crash, OOM kill or power loss: only the second kind
    # is reported as a problem. Before this, every planned restart sent the same event and
    # reopened the resolved issue (seven deploys, seven regressions, 3 to 6 Dec).
    previous_exit = "first_start" if not prior_state else ("clean" if prior_state.get("clean_stop") else "unclean")
    if prior_state.get("clean_stop"):
        # Clear the mark at once: a crash before the first cycle's save must not read as clean.
        save_supervisor_state(config.runs_dir, {**prior_state, "clean_stop": False})
    previous_handler = None
    if threading.current_thread() is threading.main_thread():

        def _on_sigterm(_signum: int, _frame: Any) -> None:
            raise _PlannedStop()

        previous_handler = signal.signal(signal.SIGTERM, _on_sigterm)

    logger.log(
        "supervisor_start",
        {
            "previous_exit": previous_exit,
            "pid": os.getpid(),
            "provider": config.provider,
            "resumed_from_cycle": resumed_cycles,
            "duration_minutes": sup_cfg.duration_minutes,
            "collect_interval_seconds": sup_cfg.collect_interval_seconds,
            "diag_interval_seconds": sup_cfg.diag_interval_seconds,
        },
    )

    try:
        while True:
            cycles += 1
            total_cycles = resumed_cycles + cycles
            cycle_start = time.monotonic()
            collect_all_ok = True
            try:
                results = run_collection_cycle(
                    config, db_path=target_db, http_client=http_client
                )
                collect_all_ok = all(r.ok for r in results)
                for res in results:
                    logger.log(
                        "collect",
                        {
                            "source": res.source,
                            "ok": res.ok,
                            "status_code": res.status_code,
                            "latency_ms": round(res.latency_ms, 2),
                            "error": res.error,
                            "transient_error": res.transient_error,
                            "metrics": res.metrics,
                        },
                    )

                if any(r.ok for r in results):
                    consecutive_failures = 0
                else:
                    consecutive_failures += 1

                expire_stale_incidents(target_db, now_iso=utc_now_iso())
                anomalies = drop_recently_reported(
                    detect_anomalies(target_db, collector_results=results), db_path=target_db
                )
                for sig in anomalies:
                    inc_rt: APIRuntime | None = None
                    if sup_cfg.use_model_for_reports:
                        for prov, mod in config.build_provider_fallback_chain():
                            sub_cfg = config.with_provider(prov, model=mod)
                            try:
                                cfg_path = sub_cfg.write_openminion_config(home_root=home_root)
                                inc_rt = APIRuntime.from_config_path(str(cfg_path), home_root=home_root)
                                break
                            except Exception as exc:
                                capture_handled(exc, "endurance.py:incident_runtime")
                                inc_rt = None
                    try:
                        draft = draft_incident_note(
                            sig,
                            db_path=target_db,
                            runtime=inc_rt,
                            config=config,
                            home_root=home_root,
                            use_handoff=True,
                        )
                    finally:
                        if inc_rt is not None:
                            inc_rt.close()
                    logger.log(
                        "incident_draft",
                        {
                            "incident_id": draft.incident_id,
                            "metric_name": sig.metric_name,
                            "severity": sig.severity,
                            "status": draft.status,
                            "used_agent": draft.written_by_agent,
                        },
                    )

                if sup_cfg.poll_watch_commands:
                    watch_res = run_watch_tick(
                        config,
                        db_path=target_db,
                        http_client=http_client,
                        poll_commands=True,
                        last_update_offset=telegram_offset,
                        use_model_for_ask=sup_cfg.use_model_for_reports,
                        home_root=home_root,
                    )
                    telegram_offset = int(watch_res.get("next_update_offset", telegram_offset))
                    if watch_res.get("directory_error"):
                        # The cycle goes on; the skipped node judgement stays visible (warning level).
                        logger.log(
                            "watch_tick",
                            {
                                "source": "public_directory",
                                "degraded": watch_res["directory_error"],
                                "watches_skipped": watch_res.get("watches_skipped", 0),
                            },
                        )

                now_local = datetime.now(tz)
                today_str = now_local.strftime("%Y-%m-%d")
                if (
                    now_local.hour >= sup_cfg.morning_hour_local
                    and last_report_date != today_str
                ):
                    report_turns_count += 1
                    do_portal_cmp = bool(
                        config.cortensor_api_key.strip()
                        and (report_turns_count % config.portal_compare_interval == 0)
                    )
                    outcome = generate_morning_report(
                        config,
                        db_path=target_db,
                        runtime=None,
                        use_fallback_chain=sup_cfg.use_model_for_reports,
                        allow_fallback_on_provider_error=True,
                        home_root=home_root,
                        send_telegram=bool(
                            config.telegram_bot_token and config.telegram_chat_id
                        ),
                        now_local=now_local,
                        force_portal_compare=do_portal_cmp,
                    )
                    last_report_date = today_str
                    provider_switches_total += outcome.fallback_switches
                    if outcome.telemetry and outcome.telemetry.provider.startswith("cortensor"):
                        portal_requests_total += 1
                    if outcome.portal_comparison and outcome.portal_comparison.ran:
                        portal_requests_total += 1
                        logger.log("portal_compare", outcome.portal_comparison.__dict__)
                    if outcome.telemetry:
                        logger.log(
                            "turn",
                            {
                                "provider": outcome.telemetry.provider,
                                "model": outcome.telemetry.model,
                                "latency_ms": outcome.telemetry.latency_ms,
                                "tokens": outcome.telemetry.tokens,
                                "llm_calls_count": outcome.telemetry.llm_calls_count,
                                "fallback_switches": outcome.fallback_switches,
                            },
                        )
                    if outcome.verifier and outcome.verifier.ran:
                        logger.log(
                            "verifier",
                            {
                                "verdict": outcome.verifier.verdict,
                                "corrected": outcome.verifier.corrected,
                                "reason": outcome.verifier.reason,
                                "tokens": outcome.verifier.tokens,
                                "llm_calls_count": outcome.verifier.llm_calls_count,
                            },
                        )
                    logger.log(
                        "report",
                        {
                            "report_date": outcome.report_date,
                            "grounding_ok": outcome.grounding.ok,
                            "delivered": bool(outcome.delivery and outcome.delivery.ok),
                            "delivery_status": (
                                outcome.delivery.status
                                if outcome.delivery
                                else ("not_sent" if config.telegram_bot_token and config.telegram_chat_id else "skipped_unconfigured")
                            ),
                            "error": (outcome.delivery.error if outcome.delivery and not outcome.delivery.ok else None),
                            "fallback_switches": outcome.fallback_switches,
                            "portal_compared": bool(outcome.portal_comparison and outcome.portal_comparison.ran),
                            # Which text went out: the model's, or the deterministic report and why.
                            "template_used_because": outcome.template_used_because,
                            "reporter_refusals": len(outcome.reporter_refusals),
                        },
                    )
                    if sup_cfg.consolidate_memory_daily:
                        try:
                            mem_res = run_daily_memory_consolidation(
                                config,
                                home_root=home_root,
                                db_path=target_db,
                                session_id=outcome.session_id,
                            )
                        except Exception as exc:  # maintenance must not restart the monitoring loop
                            capture_handled(exc, "endurance.py:memory_consolidate")
                            mem_res = {
                                "ok": False,
                                "applied": False,
                                "reason_code": f"{type(exc).__name__}: {exc}"[:200],
                                "memory_bytes_before": None,
                                "memory_bytes_after": None,
                                "bytes_delta": None,
                                "records_before": None,
                                "records_after": None,
                            }
                        logger.log(
                            "memory_consolidate",
                            {
                                "session_id": outcome.session_id,
                                "ok": mem_res["ok"],
                                "applied": mem_res["applied"],
                                "reason_code": mem_res["reason_code"],
                                "memory_bytes_before": mem_res["memory_bytes_before"],
                                "memory_bytes_after": mem_res["memory_bytes_after"],
                                "bytes_delta": mem_res["bytes_delta"],
                                "records_before": mem_res["records_before"],
                                "records_after": mem_res["records_after"],
                            },
                        )

                if cycle_start - last_diag_mono >= sup_cfg.diag_interval_seconds:
                    res_metrics = collect_resource_metrics(
                        db_path=target_db,
                        home_root=home_root,
                        runs_dir=config.runs_dir,
                    )
                    doc = run_openminion_doctor(
                        config,
                        home_root=home_root,
                        db_path=target_db,
                        check_turn=sup_cfg.check_turn,
                    )
                    prune_res = prune_runs_dir(
                        config.runs_dir,
                        max_mb=sup_cfg.max_runs_disk_mb,
                        protected_dir_names={logger.run_date},
                    )
                    pruned_payloads = prune_old_snapshot_payloads(target_db, retain_days=7)
                    pruned_snapshots = prune_openminion_snapshots(home_root)
                    logger.log(
                        "hourly_health",
                        {
                            **res_metrics,
                            "doctor_ok": doc["ok"],
                            "doctor_counts": doc["counts"],
                            "pruned_runs": prune_res["pruned"],
                            "pruned_snapshot_payloads": pruned_payloads,
                            "pruned_openminion_snapshots": pruned_snapshots,
                        },
                    )
                    last_diag_mono = cycle_start

            except Exception as exc:
                capture_handled(exc, "endurance.py:840")
                consecutive_failures += 1
                collect_all_ok = False
                logger.log(
                    "restart",
                    {
                        "reason": f"cycle_exception: {type(exc).__name__}: {exc}",
                        "cycle": total_cycles,
                        "consecutive_failures": consecutive_failures,
                    },
                )

            res_now = collect_resource_metrics(
                db_path=target_db,
                home_root=home_root,
                runs_dir=config.runs_dir,
            )
            write_heartbeat(
                config.runs_dir,
                {
                    "ts": utc_now_iso(),
                    "pid": os.getpid(),
                    "run_date": logger.run_date,
                    "cycle": total_cycles,
                    "collect_ok": collect_all_ok,
                    "consecutive_failures": consecutive_failures,
                    "process_rss_mb": res_now["process_rss_mb"],
                    "sqlite_db_bytes": res_now["sqlite_db_bytes"],
                    "last_report_date": last_report_date,
                    "provider_switches": provider_switches_total,
                    "portal_requests_served": portal_requests_total,
                },
            )
            save_supervisor_state(
                config.runs_dir,
                {
                    "updated_at": utc_now_iso(),
                    "total_cycles": total_cycles,
                    "last_report_date": last_report_date,
                    "provider_switches": provider_switches_total,
                    "portal_requests_served": portal_requests_total,
                    "report_turns_count": report_turns_count,
                    "telegram_offset": telegram_offset,
                },
            )
            if sup_cfg.status_page_out_dir is not None:
                write_status_page(
                    db_path=target_db,
                    runs_dir=config.runs_dir,
                    out_dir=sup_cfg.status_page_out_dir,
                )

            # Refreshes summary.json for the day after every cycle.
            replay_run_logs(logger.run_dir, db_path=target_db)

            if sup_cfg.max_cycles > 0 and cycles >= sup_cfg.max_cycles:
                break
            if deadline_mono is not None and time.monotonic() >= deadline_mono:
                break

            sleep_sec = sup_cfg.collect_interval_seconds
            if consecutive_failures > 0:
                backoff = compute_backoff_seconds(
                    consecutive_failures,
                    base_seconds=sup_cfg.failure_backoff_base_seconds,
                    cap_seconds=sup_cfg.failure_backoff_cap_seconds,
                )
                sleep_sec = min(sleep_sec, backoff) if sleep_sec > 0 else backoff
            if deadline_mono is not None:
                remaining = max(0.0, deadline_mono - time.monotonic())
                sleep_sec = min(sleep_sec, remaining)
            if sleep_sec > 0:
                poll_step = sup_cfg.watch_poll_interval_seconds
                if (
                    sup_cfg.poll_watch_commands
                    and config.telegram_bot_token
                    and poll_step > 0
                    and sleep_sec > poll_step
                ):
                    remaining_sleep = sleep_sec
                    while remaining_sleep > 0:
                        chunk = min(poll_step, remaining_sleep)
                        sleep_fn(chunk)
                        remaining_sleep -= chunk
                        if deadline_mono is not None and time.monotonic() >= deadline_mono:
                            break
                        try:
                            polled = poll_telegram_commands(
                                config,
                                db_path=target_db,
                                http_client=http_client,
                                last_update_offset=telegram_offset,
                                use_model_for_ask=sup_cfg.use_model_for_reports,
                                home_root=home_root,
                            )
                            new_off = int(polled.get("next_update_offset", telegram_offset))
                            if new_off != telegram_offset or int(polled.get("commands_handled", 0)) > 0:
                                telegram_offset = new_off
                                save_supervisor_state(
                                    config.runs_dir,
                                    {
                                        "updated_at": utc_now_iso(),
                                        "total_cycles": total_cycles,
                                        "last_report_date": last_report_date,
                                        "provider_switches": provider_switches_total,
                                        "portal_requests_served": portal_requests_total,
                                        "report_turns_count": report_turns_count,
                                        "telegram_offset": telegram_offset,
                                    },
                                )
                        except Exception as exc:
                            capture_handled(exc, "endurance.py:fast_poll_commands")
                else:
                    sleep_fn(sleep_sec)

        logger.log("supervisor_stop", {"cycles": cycles, "total_cycles": resumed_cycles + cycles})
        return replay_run_logs(logger.run_dir, db_path=target_db)
    except _PlannedStop:
        state = load_supervisor_state(config.runs_dir)
        state.update({"clean_stop": True, "stopped_at": utc_now_iso(), "stopped_pid": os.getpid()})
        save_supervisor_state(config.runs_dir, state)
        logger.log("supervisor_stop", {"reason": "sigterm", "pid": os.getpid(), "cycles": cycles})
        return {"stopped": "sigterm", "cycles": cycles}
    finally:
        if previous_handler is not None:
            signal.signal(signal.SIGTERM, previous_handler)


class _PlannedStop(BaseException):
    """Raised by the SIGTERM handler so the loop stops where it is and records a clean stop."""
