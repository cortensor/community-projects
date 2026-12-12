"""OpenMinion runtime helpers: session timelines, durable approvals, memctl consolidation, kill-switch audit."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

from openminion import APIRuntime
from openminion.api.queries.sessions import list_approval_events, list_pending_approvals
from openminion.cli.presentation.session_timeline import build_timeline, timeline_payload
from openminion.modules.session.approval import append_approval_event

from night_shift.config import NightShiftConfig
from night_shift.diagnostics import _extract_json_from_cli_output, resolve_openminion_executable
from night_shift.storage import (
    init_db,
    save_memory_consolidation,
    save_session_timeline,
    utc_now_iso,
)


def _truncate_text(value: object, limit: int = 180) -> str:
    text = " ".join(str(value or "").split())
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def resolve_openminion_tool_executable(name: str) -> str:
    """Resolve an OpenMinion console script (e.g. memctl) inside the active virtualenv or PATH."""
    # Do not resolve symlinks first: on Linux a venv's python is a symlink to /usr/bin/python3,
    # and the console scripts live next to the link (venv/bin), not next to its target.
    script_dir = "Scripts" if os.name == "nt" else "bin"
    dirs: list[Path] = []
    for d in (
        Path(sys.executable).parent,
        Path(sys.prefix) / script_dir,
        Path(sys.executable).resolve().parent,
    ):
        if d not in dirs:
            dirs.append(d)
    suffixes = (".exe", ".cmd", "") if os.name == "nt" else ("",)
    for d in dirs:
        for ext in suffixes:
            candidate = d / f"{name}{ext}"
            if candidate.is_file():
                return str(candidate)
    return shutil.which(name) or name


def fetch_session_timeline(
    config: NightShiftConfig,
    *,
    session_id: str,
    home_root: Path,
    limit: int = 50,
    runtime: APIRuntime | None = None,
    runner: Callable[..., Any] = subprocess.run,
) -> dict[str, Any]:
    """Read an OpenMinion session timeline via runtime SessionStore or `openminion sessions timeline --json`."""
    bounded_limit = min(5000, max(1, int(limit)))
    if runtime is not None:
        if runtime.sessions.get_session(session_id) is None:
            return {
                "ok": False,
                "session_id": session_id,
                "event_count": 0,
                "shown_count": 0,
                "entries": [],
                "error": f"unknown session {session_id!r}",
            }
        entries = build_timeline(
            messages=runtime.sessions.list_recent_messages(
                session_id=session_id,
                limit=bounded_limit,
            ),
            events=runtime.sessions.list_events(
                session_id=session_id,
                limit=bounded_limit,
                newest_first=True,
            ),
        )
        total = len(entries)
        return timeline_payload(
            session_id=session_id,
            entries=entries[-bounded_limit:],
            total=total,
        )

    cfg_path = config.write_openminion_config(home_root=home_root)
    cmd = [
        # The resolver returns a command prefix (a list); 11 Dec: passing it unpacked as one
        # element made `night-shift timeline` fail on Linux with "expected str ... not list".
        *resolve_openminion_executable(),
        "--home-root",
        str(home_root),
        "--config",
        str(cfg_path),
        "sessions",
        "timeline",
        "--limit",
        str(bounded_limit),
        "--json",
        session_id,
    ]
    proc = runner(cmd, capture_output=True, text=True, check=False)
    combined = "\n".join(part for part in (proc.stdout, proc.stderr) if part)
    payload = _extract_json_from_cli_output(proc.stdout or "")
    if payload is None:
        return {
            "ok": False,
            "session_id": session_id,
            "event_count": 0,
            "shown_count": 0,
            "entries": [],
            "error": _truncate_text(combined or f"exit={proc.returncode}", 240),
        }
    return payload


def extract_timeline_excerpt(
    payload: dict[str, Any],
    *,
    session_id: str,
    workflow: str,
    reference_id: str | None = None,
) -> dict[str, Any]:
    """Build a compact excerpt highlighting tool calls, outcomes, and turn closure."""
    raw_entries = list(payload.get("entries") or [])
    compact_entries: list[dict[str, Any]] = []
    tool_calls: list[dict[str, Any]] = []
    outcomes: list[dict[str, Any]] = []
    turn_closure = "no_events"

    for entry in raw_entries:
        if not isinstance(entry, dict):
            continue
        event_type = str(entry.get("event_type") or "").strip()
        kind = str(entry.get("kind") or "").strip()
        actor = str(entry.get("actor") or "").strip()
        status = str(entry.get("status") or "").strip()
        summary = _truncate_text(entry.get("summary") or event_type or kind)
        compact = {
            "seq": int(entry.get("seq") or 0),
            "timestamp": str(entry.get("timestamp") or ""),
            "kind": kind,
            "actor": actor,
            "event_type": event_type,
            "summary": summary,
            "status": status,
        }
        compact_entries.append(compact)

        if (
            event_type.startswith("tool.")
            or kind in {"tool", "approval"}
            or event_type.startswith("approval.")
            or event_type == "policy_confirmation_prompt"
        ):
            tool_calls.append(
                {
                    "seq": compact["seq"],
                    "timestamp": compact["timestamp"],
                    "event_type": event_type,
                    "summary": summary,
                    "status": status,
                }
            )

        if (
            event_type
            in {
                "run.completed",
                "run.failed",
                "turn.outcome",
                "turn.completed",
                "turn.failed",
                "turn.cancelled",
                "turn.interrupted",
                "memory.capture.result",
                "policy_confirmation_prompt",
            }
            or event_type.startswith("approval.")
            or status
        ):
            outcomes.append(
                {
                    "seq": compact["seq"],
                    "timestamp": compact["timestamp"],
                    "event_type": event_type,
                    "summary": summary,
                    "status": status or event_type,
                }
            )

        if event_type in {
            "run.completed",
            "run.failed",
            "turn.completed",
            "turn.failed",
            "turn.cancelled",
            "turn.interrupted",
        }:
            turn_closure = f"{event_type} ({status})" if status else event_type

    if turn_closure == "no_events" and compact_entries:
        last = compact_entries[-1]
        turn_closure = str(last.get("status") or last.get("event_type") or last.get("kind") or "recorded")

    return {
        "ok": bool(payload.get("ok", True)),
        "session_id": str(payload.get("session_id") or session_id),
        "workflow": workflow,
        "reference_id": reference_id,
        "captured_at": utc_now_iso(),
        "event_count": int(payload.get("event_count") or len(compact_entries)),
        "shown_count": int(payload.get("shown_count") or len(compact_entries)),
        "tool_calls": tool_calls[-15:],
        "outcomes": outcomes[-10:],
        "turn_closure": turn_closure,
        "entries": compact_entries[-12:],
        "error": payload.get("error"),
    }


def capture_and_store_session_timeline(
    config: NightShiftConfig,
    *,
    db_path: Path,
    session_id: str,
    workflow: str,
    home_root: Path,
    reference_id: str | None = None,
    runtime: APIRuntime | None = None,
    limit: int = 50,
    runner: Callable[..., Any] = subprocess.run,
) -> dict[str, Any]:
    """Read an OpenMinion session timeline, extract its excerpt, and persist to SQLite."""
    init_db(db_path)
    payload = fetch_session_timeline(
        config,
        session_id=session_id,
        home_root=home_root,
        limit=limit,
        runtime=runtime,
        runner=runner,
    )
    excerpt = extract_timeline_excerpt(
        payload,
        session_id=session_id,
        workflow=workflow,
        reference_id=reference_id,
    )
    save_session_timeline(
        db_path,
        captured_at=excerpt["captured_at"],
        session_id=excerpt["session_id"],
        workflow=workflow,
        reference_id=reference_id,
        turn_closure=excerpt["turn_closure"],
        event_count=int(excerpt["event_count"]),
        excerpt=excerpt,
    )
    return excerpt


def record_durable_approval_requested(
    runtime: APIRuntime,
    *,
    session_id: str,
    incident_id: str,
    consent_preview: str,
    requested_at: str,
    expires_at: str,
    tool_name: str = "publish_incident_note",
    trace_id: str | None = None,
    agent_id: str = "night-shift",
    channel: str = "console",
    target: str = "api-user",
) -> Any:
    """Persist an OpenMinion canonical `approval.requested` event in the session store."""
    runtime.sessions.resolve_session(
        session_id=session_id,
        agent_id=agent_id,
        channel=channel,
        target=target,
    )
    return append_approval_event(
        runtime.sessions,
        session_id=session_id,
        phase="requested",
        agent_id=agent_id,
        payload={
            "approval_id": incident_id,
            "trace_id": trace_id or f"trace-{incident_id}",
            "tool_name": tool_name,
            "consent_preview": _truncate_text(consent_preview, 180),
            "requested_at": requested_at,
            "expires_at": expires_at,
        },
        live=False,
    )


def record_durable_approval_resolved(
    runtime: APIRuntime,
    *,
    session_id: str,
    incident_id: str,
    consent_preview: str,
    decision: str | None,
    outcome: str,
    resolved_at: str,
    tool_name: str = "publish_incident_note",
    trace_id: str | None = None,
    agent_id: str = "night-shift",
    channel: str = "console",
    target: str = "api-user",
) -> Any:
    """Persist an OpenMinion canonical `approval.resolved` event in the session store."""
    runtime.sessions.resolve_session(
        session_id=session_id,
        agent_id=agent_id,
        channel=channel,
        target=target,
    )
    return append_approval_event(
        runtime.sessions,
        session_id=session_id,
        phase="resolved",
        agent_id=agent_id,
        payload={
            "approval_id": incident_id,
            "trace_id": trace_id or f"trace-{incident_id}",
            "tool_name": tool_name,
            "consent_preview": _truncate_text(consent_preview, 180),
            "decision": decision,
            "outcome": outcome,
            "resolved_at": resolved_at,
        },
        live=False,
    )


def list_durable_approvals(
    config: NightShiftConfig,
    *,
    home_root: Path,
    session_id: str | None = None,
    runtime: APIRuntime | None = None,
) -> dict[str, Any]:
    """Query pending and historical approval records from OpenMinion durable storage."""
    existing_cfg = home_root / ".openminion" / "agents.json"
    cfg_path = (
        existing_cfg
        if existing_cfg.is_file()
        else config.write_openminion_config(home_root=home_root)
    )
    own_rt = runtime is None
    rt = runtime or APIRuntime.from_config_path(str(cfg_path), home_root=home_root)
    try:
        all_pending: list[dict[str, Any]] = []
        all_events: list[dict[str, Any]] = []
        target_sessions: list[str]
        if session_id is not None:
            target_sessions = [session_id]
        else:
            seen: set[str] = set()
            target_sessions = []
            for item in rt.sessions.list_sessions(limit=200):
                sid = str(getattr(item, "id", "") or getattr(item, "session_id", "") or "")
                if sid and sid not in seen:
                    seen.add(sid)
                    target_sessions.append(sid)
        for sid in target_sessions:
            pending_res = list_pending_approvals(
                str(cfg_path),
                session_id=sid,
                runtime=rt,
            )
            all_pending.extend(list(pending_res.get("approvals") or []))
            evs, _complete = list_approval_events(
                str(cfg_path),
                session_id=sid,
                runtime=rt,
            )
            all_events.extend(evs)
        return {
            "ok": True,
            "pending": all_pending,
            "pending_count": len(all_pending),
            "events": all_events,
        }
    finally:
        if own_rt:
            rt.close()


def measure_memory_dir_bytes(home_root: Path) -> int:
    """Measure SQLite file size under `.openminion/memory` for before/after reporting."""
    mem_dir = home_root / ".openminion" / "memory"
    if not mem_dir.is_dir():
        return 0
    total = 0
    for p in mem_dir.iterdir():
        if p.is_file() and (".db" in p.name):
            total += p.stat().st_size
    return total


def _memctl_stats_summary(
    memctl_exe: str,
    *,
    home_root: Path,
    env: dict[str, str],
    runner: Callable[..., Any],
) -> dict[str, Any]:
    proc = runner(
        [memctl_exe, "--home-root", str(home_root), "stats", "--json"],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    parsed = _extract_json_from_cli_output(proc.stdout or "")
    return parsed if isinstance(parsed, dict) else {}


def _count_memctl_records(stats: dict[str, Any]) -> int:
    active = int(stats.get("active_record_count") or 0)
    candidates = sum(int(v or 0) for v in (stats.get("candidate_counts") or {}).values())
    return active + candidates


def run_daily_memory_consolidation(
    config: NightShiftConfig,
    *,
    home_root: Path,
    db_path: Path | None = None,
    session_id: str,
    agent_id: str = "night-shift",
    turn_id: str = "manual",
    model: str | None = None,
    force: bool = False,
    runner: Callable[..., Any] = subprocess.run,
) -> dict[str, Any]:
    """Measure memory stats/bytes, invoke `memctl consolidate --json`, and record the result."""
    memctl_exe = resolve_openminion_tool_executable("memctl")
    target_scope = f"agent:{agent_id}"
    env = os.environ.copy()
    env.setdefault("OPENMINION_HOME", str(home_root))
    if config.openrouter_api_key and not env.get("OPENROUTER_API_KEY"):
        env["OPENROUTER_API_KEY"] = config.openrouter_api_key

    bytes_before = measure_memory_dir_bytes(home_root)
    stats_before = _memctl_stats_summary(memctl_exe, home_root=home_root, env=env, runner=runner)
    records_before = _count_memctl_records(stats_before)

    cmd = [
        memctl_exe,
        "--home-root",
        str(home_root),
        "consolidate",
        "--session-id",
        session_id,
        "--agent-id",
        agent_id,
        "--target-scope",
        target_scope,
        "--turn-id",
        turn_id,
        "--json",
    ]
    if model:
        cmd.extend(["--model", model])
    if force:
        cmd.append("--force")

    proc = runner(cmd, capture_output=True, text=True, check=False, env=env)
    bytes_after = measure_memory_dir_bytes(home_root)
    stats_after = _memctl_stats_summary(memctl_exe, home_root=home_root, env=env, runner=runner)
    records_after = _count_memctl_records(stats_after)

    parsed = _extract_json_from_cli_output(proc.stdout or "")
    reason_code = ""
    applied = False
    ok = proc.returncode == 0
    if isinstance(parsed, dict):
        reason_code = str(parsed.get("reason_code") or "")
        applied = bool(parsed.get("applied", False))
        # NO_RECENT_ROLLOUT is a structured non-error no-op exit(1) from memctl
        if proc.returncode == 0 or reason_code:
            ok = ok or reason_code in {
                "OK",
                "NO_RECENT_ROLLOUT",
                "IDLE_GATE_NOT_MET",
                "ALREADY_CONSOLIDATED",
            }
    else:
        reason_code = f"CLI_EXIT_{proc.returncode}"
        parsed = {
            "exit_code": proc.returncode,
            "stderr": _truncate_text(proc.stderr or proc.stdout or "", 240),
        }

    result = {
        "recorded_at": utc_now_iso(),
        "session_id": session_id,
        "agent_id": agent_id,
        "target_scope": target_scope,
        "ok": ok,
        "exit_code": int(proc.returncode),
        "applied": applied,
        "reason_code": reason_code,
        "memory_bytes_before": bytes_before,
        "memory_bytes_after": bytes_after,
        "bytes_delta": bytes_after - bytes_before,
        "records_before": records_before,
        "records_after": records_after,
        "stats_before": stats_before,
        "stats_after": stats_after,
        "raw": parsed,
    }
    if db_path is not None:
        init_db(db_path)
        save_memory_consolidation(
            db_path,
            recorded_at=result["recorded_at"],
            session_id=session_id,
            agent_id=agent_id,
            target_scope=target_scope,
            ok=ok,
            applied=applied,
            reason_code=reason_code,
            memory_bytes_before=bytes_before,
            memory_bytes_after=bytes_after,
            records_before=records_before,
            records_after=records_after,
            raw_payload=result,
        )
    return result


def read_kill_switch_audit_records(
    config: NightShiftConfig | None = None,
    *,
    home_root: Path | None = None,
    runtime: APIRuntime | None = None,
) -> list[dict[str, Any]]:
    """Read persisted OpenMinion kill-switch intervention audit records."""
    own_rt = runtime is None
    rt = runtime
    if rt is None:
        if config is None or home_root is None:
            raise ValueError("config and home_root are required when runtime is None")
        cfg_path = config.write_openminion_config(home_root=home_root)
        rt = APIRuntime.from_config_path(str(cfg_path), home_root=home_root)
    try:
        audit_log = getattr(rt, "durable_audit_log", None)
        if audit_log is None or not hasattr(audit_log, "iter_records"):
            return []
        records: list[dict[str, Any]] = []
        for event_id, event in audit_log.iter_records():
            if (
                getattr(event, "policy_ref", "") == "kill_switch"
                or getattr(event, "kind", "") == "intervention_issued"
            ):
                ts = getattr(event, "timestamp", None)
                records.append(
                    {
                        "audit_event_id": str(event_id),
                        "kind": str(getattr(event, "kind", "")),
                        "actor_ref": str(getattr(event, "actor_ref", "")),
                        "target_ref": str(getattr(event, "target_ref", "")),
                        "timestamp": ts.isoformat() if hasattr(ts, "isoformat") else str(ts),
                        "trace_id": str(getattr(event, "trace_id", "")),
                        "session_id": str(getattr(event, "session_id", "")),
                        "policy_ref": str(getattr(event, "policy_ref", "")),
                        "immutable": bool(getattr(event, "immutable", False)),
                        "aggregate": bool(getattr(event, "aggregate", False)),
                    }
                )
        return records
    finally:
        if own_rt and rt is not None:
            rt.close()
