"""Static public status page generator."""

from __future__ import annotations

import html
import re
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from night_shift.charts import line_chart_svg, scatter_by_series_svg, window_points
from night_shift.observability import capture_handled
from night_shift.portal_probe import PROBE_MAX_TOKENS, PROBE_TIMEOUT_SECONDS, load_probe_history
from night_shift.storage import (
    connect_db,
    get_latest_session_timeline,
    get_metric_history,
    get_recent_reports,
    init_db,
    list_incidents,
    list_memory_consolidations,
    list_session_timelines,
)

TRACKED_SIGNAL_KEYS = (
    "portal.healthy",
    "portal.tracked_sessions",
    "dashboard.active_nodes_5m",
    "dashboard.total_nodes_registered",
    "explorer.average_block_time_ms",
    "explorer.transactions_today",
    "explorer.total_blocks",
)


_DATED_RUN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


PUBLIC_CHANNEL = "cortensor_night_shift"


def _read_json_if_exists(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError) as exc:
        capture_handled(exc, "status_page.py:39")
        return {}


STALE_AFTER_SECONDS = 2 * 900 + 300
# Seven days of 15-minute collections, with room for extra manual runs.
CHART_SAMPLES = 7 * 96 + 64


def _parse_ts(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _human_utc(value: Any) -> str:
    """'5 Dec 2026, 13:07 UTC' instead of a raw ISO stamp with microseconds."""
    ts = _parse_ts(value)
    if ts is None:
        return str(value or "")
    ts = ts.astimezone(timezone.utc)
    return f"{ts.day} {ts.strftime('%b %Y, %H:%M')} UTC"


def _unattended_summary(
    *,
    now: datetime,
    first_start: datetime | None,
    last_start: datetime | None,
    heartbeat: dict[str, Any],
    sup_state: dict[str, Any],
    automatic_restarts: int | None,
) -> dict[str, Any]:
    """The headline numbers: how long the agent has run without anyone touching it."""
    last_beat = _parse_ts(heartbeat.get("ts"))
    beat_age = (now - last_beat).total_seconds() if last_beat else None
    cycles = int(sup_state.get("total_cycles", 0) or heartbeat.get("cycle", 0) or 0)
    return {
        "running_since": first_start.isoformat() if first_start else None,
        "running_hours": round((now - first_start).total_seconds() / 3600.0, 1) if first_start else 0.0,
        "hands_off_since": last_start.isoformat() if last_start else None,
        "hands_off_hours": round((now - last_start).total_seconds() / 3600.0, 1) if last_start else 0.0,
        "collection_cycles": cycles,
        "automatic_restarts": automatic_restarts,
        "last_collection_at": last_beat.isoformat() if last_beat else None,
        "last_collection_age_seconds": round(beat_age) if beat_age is not None else None,
        "stale": beat_age is None or beat_age > STALE_AFTER_SECONDS,
    }


def _span(hours: float) -> str:
    days, rem = divmod(int(round(hours)), 24)
    return f"{days} d {rem} h" if days else f"{rem} h"


def collect_status_data(
    *,
    db_path: Path,
    runs_dir: Path,
    automatic_restarts: int | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Assemble status metrics, 7-day timeline, provider latency, and Portal workload count."""
    init_db(db_path)

    with connect_db(db_path) as conn:
        snap_row = conn.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN ok = 1 THEN 1 ELSE 0 END) AS ok_count,
                SUM(CASE WHEN ok = 0 THEN 1 ELSE 0 END) AS fail_count,
                AVG(CASE WHEN ok = 1 THEN latency_ms END) AS avg_latency_ms
            FROM snapshots
            """
        ).fetchone()

    total_collects = int(snap_row["total"] or 0) if snap_row else 0
    ok_collects = int(snap_row["ok_count"] or 0) if snap_row else 0
    fail_collects = int(snap_row["fail_count"] or 0) if snap_row else 0
    uptime_pct = round((ok_collects / total_collects) * 100.0, 2) if total_collects else 100.0
    avg_collect_latency_ms = round(float(snap_row["avg_latency_ms"] or 0.0), 2) if snap_row else 0.0

    heartbeat = _read_json_if_exists(runs_dir / "heartbeat.json")
    sup_state = _read_json_if_exists(runs_dir / "supervisor_state.json")

    now = now or datetime.now(timezone.utc)

    daily_timeline: list[dict[str, Any]] = []
    portal_requests_served_state = int(sup_state.get("portal_requests_served", 0) or 0)
    provider_latencies: list[float] = []
    restarts_total = 0
    starts_total = 0
    portal_from_events = 0
    daily_portal_counts: list[int] = []
    first_start: datetime | None = None
    last_start: datetime | None = None
    start_times: list[str] = []

    if runs_dir.is_dir():
        # Only dated run folders (YYYY-MM-DD) are part of the run; drill and sample folders are not.
        for day_dir in sorted(p for p in runs_dir.iterdir() if p.is_dir() and _DATED_RUN.match(p.name)):
            events_file = day_dir / "events.jsonl"
            if not events_file.is_file():
                continue
            d_ok = 0
            d_fail = 0
            d_restarts = 0
            d_starts = 0
            d_portal = 0
            for raw_line in events_file.read_text(encoding="utf-8").splitlines():
                raw_line = raw_line.strip()
                if not raw_line:
                    continue
                try:
                    ev = json.loads(raw_line)
                except ValueError as exc:
                    capture_handled(exc, "status_page.py:92")
                    continue
                et = ev.get("event_type")
                if et == "collect":
                    if ev.get("ok"):
                        d_ok += 1
                    else:
                        d_fail += 1
                elif et == "restart":
                    d_restarts += 1
                elif et == "supervisor_start":
                    d_starts += 1
                    started = _parse_ts(ev.get("ts"))
                    if started is not None:
                        start_times.append(started.isoformat())
                        first_start = started if first_start is None else min(first_start, started)
                        last_start = started if last_start is None else max(last_start, started)

                elif et == "turn" and ev.get("latency_ms") is not None:
                    provider_latencies.append(float(ev["latency_ms"]))
                    if str(ev.get("provider") or "").startswith("cortensor"):
                        d_portal += 1
                elif et == "portal_compare" and ev.get("portal_ok") is not None:
                    d_portal += 1
            restarts_total += d_restarts
            starts_total += d_starts
            portal_from_events += d_portal
            daily_portal_counts.append(d_portal)
            daily_timeline.append(
                {
                    "date": day_dir.name,
                    "collections_ok": d_ok,
                    "collections_failed": d_fail,
                    "restarts": d_restarts,
                    "starts": d_starts,
                }
            )

    # The morning report card each day: when it reached the public channel, and its post.
    cards: dict[str, dict[str, Any]] = {}
    cards_path = runs_dir / "morning-cards.jsonl"
    if cards_path.exists():
        for line in cards_path.read_text(encoding="utf-8").splitlines():
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if rec.get("ok") and rec.get("message_id") and rec.get("report_date"):
                cards[str(rec["report_date"])] = rec
    for row in daily_timeline:
        card = cards.get(row["date"])
        if card:
            row["report_at"] = card.get("at")
            row["report_url"] = f"https://t.me/{PUBLIC_CHANNEL}/{int(card['message_id'])}"

    probe_history = load_probe_history(runs_dir, days=7)
    probe_requests = int(probe_history.get("requests_sent") or 0)
    # Sum portal_compare/turn events over the same last-7-days slice as daily_timeline[-7:] and probe_history(days=7).
    portal_from_events_7d = sum(daily_portal_counts[-7:])
    portal_requests_7d = (
        (portal_from_events_7d + probe_requests)
        if (portal_from_events > 0 or probe_requests > 0)
        else portal_requests_served_state
    )
    portal_requests_total = max(portal_requests_served_state, portal_from_events) + probe_requests
    unattended = _unattended_summary(
        now=now,
        first_start=first_start,
        last_start=last_start,
        heartbeat=heartbeat,
        sup_state=sup_state,
        automatic_restarts=automatic_restarts,
    )

    signal_history: dict[str, list[dict[str, Any]]] = {}
    for key in TRACKED_SIGNAL_KEYS:
        hist = get_metric_history(db_path, key, limit=96)
        if hist:
            signal_history[key] = hist

    chart_now = now
    chart_series = {
        "active_nodes": [
            [at.isoformat(), v]
            for at, v in window_points(
                get_metric_history(db_path, "dashboard.active_nodes_5m", limit=CHART_SAMPLES), now=chart_now
            )
        ],
        "block_time_s": [
            [at.isoformat(), round(v, 3)]
            for at, v in window_points(
                get_metric_history(db_path, "explorer.average_block_time_ms", limit=CHART_SAMPLES),
                now=chart_now,
                scale=0.001,
            )
        ],
        "process_starts": start_times,
    }

    reports = get_recent_reports(db_path, limit=3)
    incidents = list_incidents(db_path)[:20]

    latest_timeline_row = (
        get_latest_session_timeline(db_path, workflow="morning_report")
        or get_latest_session_timeline(db_path)
    )
    last_night_timeline = (
        latest_timeline_row.get("excerpt") if latest_timeline_row else None
    )
    recent_timelines = [
        row.get("excerpt") for row in list_session_timelines(db_path, limit=5) if row.get("excerpt")
    ]

    pending_approvals: list[dict[str, Any]] = []
    decided_approvals: list[dict[str, Any]] = []
    for inc in incidents:
        record = {
            "incident_id": inc["id"],
            "metric_name": inc["metric_name"],
            "severity": inc["severity"],
            "status": inc["status"],
            "created_at": inc["created_at"],
            "expires_at": inc["expires_at"],
            "decided_at": inc.get("decided_at"),
            "decision_reason": inc.get("decision_reason") or "",
            "summary": inc["summary"],
            "source": "sqlite",
        }
        if inc["status"] == "pending_approval":
            pending_approvals.append(record)
        else:
            decided_approvals.append(record)

    durable_pending: list[dict[str, Any]] = []
    durable_events: list[dict[str, Any]] = []
    inferred_home = runs_dir.parent
    if (inferred_home / ".openminion").is_dir():
        try:
            from night_shift.config import NightShiftConfig
            from night_shift.openminion_ops import list_durable_approvals

            cfg = NightShiftConfig.from_env(root=inferred_home)
            dur = list_durable_approvals(cfg, home_root=inferred_home)
            durable_pending = list(dur.get("pending") or [])
            durable_events = list(dur.get("events") or [])
        except Exception as exc:
            capture_handled(exc, "status_page.py:171")
            durable_pending = []
            durable_events = []

    mem_consolidations = list_memory_consolidations(db_path, limit=7)

    avg_turn_ms = (
        round(sum(provider_latencies) / len(provider_latencies), 2)
        if provider_latencies
        else 0.0
    )

    return {
        "generated_at": now.isoformat(),
        "unattended": unattended,
        "uptime_pct": uptime_pct,
        "collections_ok": ok_collects,
        "collections_failed": fail_collects,
        "avg_collector_latency_ms": avg_collect_latency_ms,
        "avg_provider_turn_ms": avg_turn_ms,
        "provider_fallback_switches": int(sup_state.get("provider_switches", 0) or 0),
        "portal_requests_served_this_week": portal_requests_7d,
        "portal_requests_served_total": portal_requests_total,
        "restarts": restarts_total,
        "process_starts": starts_total,
        "heartbeat": heartbeat,
        "daily_timeline": daily_timeline[-7:],
        "last_report": reports[0] if reports else None,
        "last_night_timeline": last_night_timeline,
        "recent_timelines": recent_timelines,
        "incidents": incidents[:10],
        "approvals_history": {
            "pending": pending_approvals,
            "decided": decided_approvals,
            "openminion_pending": durable_pending,
            "openminion_events": durable_events[-20:],
        },
        "memory_consolidations": mem_consolidations,
        "signal_history": signal_history,
        "portal_probe": probe_history,
        "chart_series": chart_series,
        "field_log": _read_json_if_exists(runs_dir.parent / "docs" / "field-log.json").get("entries") or [],
    }


def _render_unattended(u: dict[str, Any]) -> str:
    if not u or not u.get("running_since"):
        return ""
    restarts = u.get("automatic_restarts")
    restarts_text = "n/a" if restarts is None else str(restarts)
    last = _parse_ts(u.get("last_collection_at"))
    last_text = last.strftime("%H:%M UTC") if last else "none yet"
    since = _parse_ts(u.get("running_since"))
    hands_off = _parse_ts(u.get("hands_off_since"))
    state = "stale" if u.get("stale") else "live"
    label = "NO HEARTBEAT" if u.get("stale") else "RUNNING"
    return f"""
    <section class="banner {state}" id="unattended">
      <div class="headline"><span class="dot"></span>{label} · up {_span(float(u.get('running_hours') or 0))} · {int(u.get('collection_cycles') or 0)} collection cycles · {html.escape(restarts_text)} crash restarts · last collection {html.escape(last_text)}</div>
      <div class="fine">First start {html.escape(since.strftime('%d %b %H:%M UTC') if since else 'n/a')}. Hands-off for {_span(float(u.get('hands_off_hours') or 0))} since the last deploy ({html.escape(hands_off.strftime('%d %b %H:%M UTC') if hands_off else 'n/a')}). Crash restarts are systemd's automatic restarts of the service (NRestarts); every deploy is listed in the field report.</div>
    </section>"""


def _probe_cell(rec: dict[str, Any] | None) -> str:
    if not rec:
        return "<td class='mono muted'>—</td>"
    if rec.get("ok"):
        if rec.get("grounded"):
            mark = "grounded"
        elif rec.get("finish_reason") == "length":
            mark = "cut off at the token limit"
        else:
            mark = "numbers missing"
        return f"<td class='mono ok'>{float(rec.get('latency_ms') or 0) / 1000:.1f} s · {mark}</td>"
    if rec.get("timed_out"):
        return f"<td class='mono bad'>no answer in {float(rec.get('latency_ms') or 0) / 1000:.0f} s</td>"
    return f"<td class='mono bad'>{html.escape(str(rec.get('error') or 'failed'))}</td>"


def _render_portal_probe(probe: dict[str, Any]) -> str:
    models = list(probe.get("models") or [])
    days = list(probe.get("days") or [])
    head = "".join(f"<th>{html.escape(m)}</th>" for m in models)
    if days:
        rows = "".join(
            f"<tr><td class='mono'>{html.escape(str(d['date']))}</td>"
            + "".join(_probe_cell((d.get("results") or {}).get(m)) for m in models)
            + "</tr>"
            for d in reversed(days)
        )
    else:
        rows = f"<tr><td colspan='{len(models) + 1}'>First probe runs at 08:30 UTC.</td></tr>"
    return f"""
    <section class="card" id="portal-health">
      <h2>Cortensor Portal health (daily probe)</h2>
      <p class="sub">Once a day every Portal model gets the same one-sentence request with three fixed numbers. Grounded = the answer kept all three numbers. Up to {PROBE_MAX_TOKENS:,} output tokens (300 until 9 Dec 2026, when reasoning models spent the whole budget before answering), timeout {PROBE_TIMEOUT_SECONDS:.0f} s.</p>
      <table>
        <thead><tr><th>Date (UTC)</th>{head}</tr></thead>
        <tbody>{rows}</tbody>
      </table>
    </section>"""


def _render_charts(data: dict[str, Any]) -> str:
    series = data.get("chart_series") or {}
    now = _parse_ts(data.get("generated_at")) or datetime.now(timezone.utc)

    def pts(key: str) -> list[tuple[datetime, float]]:
        out = []
        for at, value in series.get(key) or []:
            parsed = _parse_ts(at)
            if parsed is not None:
                out.append((parsed, float(value)))
        return out

    since = _parse_ts((data.get("unattended") or {}).get("running_since"))
    marks = [(t, "process start (deploy)") for t in (_parse_ts(v) for v in series.get("process_starts") or []) if t]
    probe_points: dict[str, list[tuple[datetime, float | None]]] = {}
    probe = data.get("portal_probe") or {}
    for model in probe.get("models") or []:
        probe_points[model] = []
        for day in probe.get("days") or []:
            rec = (day.get("results") or {}).get(model)
            at = _parse_ts(rec.get("at")) if rec else None
            if rec and at:
                probe_points[model].append((at, float(rec["latency_ms"]) / 1000 if rec.get("ok") else None))
    return f"""
    <section class="card" id="charts">
      <h2>Since the first start (up to 7 days)</h2>
      <p class="sub">One point per 15-minute collection. Dashed lines are process starts (deploys).</p>
      {line_chart_svg(pts("active_nodes"), title="Active Cortensor nodes (5 min)", unit="nodes", now=now, marks=marks, since=since)}
      {line_chart_svg(pts("block_time_s"), title="Average block time", unit="s", now=now, marks=marks, since=since)}
      {scatter_by_series_svg(probe_points, title="Portal answer time per model (daily probe)", now=now, ceiling=150.0, since=since)}
    </section>"""


def _render_field_log(entries: list[dict[str, Any]]) -> str:
    if not entries:
        return ""
    items = ""
    for e in entries:
        seen = _parse_ts(e.get("seen_at"))
        fixed = _parse_ts(e.get("fixed_at"))
        commit = html.escape(str(e.get("commit") or ""))
        items += f"""
      <li>
        <div class="when mono">{html.escape(seen.strftime('%d %b %H:%M') if seen else '')} UTC · {html.escape(str(e.get('source') or ''))}</div>
        <p><b>Saw.</b> {html.escape(str(e.get('saw') or ''))}</p>
        <p><b>Did.</b> {html.escape(str(e.get('did') or ''))}</p>
        <p><b>Result.</b> {html.escape(str(e.get('result') or ''))} <span class="sub mono">fixed {html.escape(fixed.strftime('%d %b %H:%M') if fixed else '')} UTC · <a href="https://github.com/bck-stack/night-shift/commit/{commit}">{commit}</a></span></p>
      </li>"""
    return f"""
    <section class="card" id="field-log">
      <h2>Field log: what went wrong on the live run and how it was fixed</h2>
      <p class="sub">Newest first. Every fix shipped with tests; the full write-up is in docs/FIELD-REPORT.md.</p>
      <ol class="log">{items}
      </ol>
    </section>"""


def render_status_html(data: dict[str, Any]) -> str:
    last_rep = data.get("last_report") or {}
    rep_body = html.escape(str(last_rep.get("body") or "No report generated yet."))
    rep_date = html.escape(str(last_rep.get("report_date") or "pending"))

    def _report_cell(row: dict[str, Any]) -> str:
        url = row.get("report_url")
        if not url:
            return "–"
        at = _parse_ts(row.get("report_at"))
        label = f"posted {at.strftime('%H:%M')} UTC" if at else "posted"
        return f'<a href="{html.escape(str(url))}" target="_blank" rel="noreferrer">{label}</a>'

    timeline_rows = "".join(
        f"<tr><td>{html.escape(str(row['date']))}</td><td>{row['collections_ok']}</td><td>{row['collections_failed']}</td><td>{_report_cell(row)}</td><td>{row.get('starts', 0)}</td><td>{row['restarts']}</td></tr>"
        for row in (data.get("daily_timeline") or [])
    ) or "<tr><td colspan='6'>No run directories recorded yet.</td></tr>"

    signal_rows = ""
    for sig, hist in (data.get("signal_history") or {}).items():
        latest = hist[-1]
        vals = [float(item["metric_value"]) for item in hist]
        signal_rows += (
            f"<tr><td class='mono'>{html.escape(sig)}</td>"
            f"<td class='mono'>{latest['metric_value']}</td>"
            f"<td class='mono'>{min(vals):.2f} .. {max(vals):.2f}</td>"
            f"<td>{len(hist)}</td></tr>"
        )
    if not signal_rows:
        signal_rows = "<tr><td colspan='4'>No metric history stored yet.</td></tr>"

    inc_rows = "".join(
        f"<tr><td class='mono'>{html.escape(str(i['id']))}</td><td>{html.escape(str(i['metric_name']))}</td>"
        f"<td>{html.escape(str(i['status']))}</td><td>{html.escape(str(i['summary']))}</td></tr>"
        for i in (data.get("incidents") or [])
    ) or "<tr><td colspan='4'>No incidents recorded.</td></tr>"

    tl = data.get("last_night_timeline") or {}
    tl_entries = list(tl.get("entries") or [])
    if tl_entries:
        tl_meta = (
            f"Session: {html.escape(str(tl.get('session_id') or 'n/a'))} | "
            f"Closure: {html.escape(str(tl.get('turn_closure') or 'unknown'))} | "
            f"Events: {int(tl.get('event_count') or len(tl_entries))} | "
            f"Tool calls: {len(tl.get('tool_calls') or [])}"
        )
        tl_rows = "".join(
            f"<tr><td class='mono'>{int(e.get('seq') or 0)}</td>"
            f"<td class='mono'>{html.escape(str(e.get('timestamp') or ''))}</td>"
            f"<td class='mono'>{html.escape(str(e.get('event_type') or e.get('kind') or ''))}</td>"
            f"<td>{html.escape(str(e.get('summary') or ''))}</td>"
            f"<td>{html.escape(str(e.get('status') or ''))}</td></tr>"
            for e in tl_entries
        )
    else:
        tl_meta = "No OpenMinion session timeline captured yet."
        tl_rows = "<tr><td colspan='5'>No session timeline entries recorded yet.</td></tr>"

    app_hist = data.get("approvals_history") or {}
    pending_list = list(app_hist.get("pending") or [])
    decided_list = list(app_hist.get("decided") or [])
    dur_pending_list = list(app_hist.get("openminion_pending") or [])
    dur_events_list = list(app_hist.get("openminion_events") or [])
    app_rows = ""
    for row in pending_list + decided_list:
        app_rows += (
            f"<tr><td class='mono'>{html.escape(str(row.get('incident_id') or ''))}</td>"
            f"<td>{html.escape(str(row.get('status') or ''))}</td>"
            f"<td class='mono'>{html.escape(str(row.get('decided_at') or 'pending'))}</td>"
            f"<td>{html.escape(str(row.get('decision_reason') or 'awaiting human decision'))}</td></tr>"
        )
    for ev in dur_events_list:
        p = ev.get("payload") or {}
        app_rows += (
            f"<tr><td class='mono'>{html.escape(str(p.get('approval_id') or ''))} (openminion)</td>"
            f"<td>{html.escape(str(ev.get('event_type') or ''))}</td>"
            f"<td class='mono'>{html.escape(str(ev.get('created_at') or ''))}</td>"
            f"<td>{html.escape(str(p.get('outcome') or p.get('tool_name') or ''))}</td></tr>"
        )
    if not app_rows:
        app_rows = "<tr><td colspan='4'>No approval records recorded yet.</td></tr>"
    approval_summary = (
        f"Pending SQLite: {len(pending_list)} · Decided SQLite: {len(decided_list)} · "
        f"OpenMinion Durable Pending: {len(dur_pending_list)} · OpenMinion Events: {len(dur_events_list)}"
    )

    mem_rows = "".join(
        f"<tr><td class='mono'>{html.escape(str(m.get('recorded_at') or ''))}</td>"
        f"<td class='mono'>{html.escape(str(m.get('session_id') or ''))}</td>"
        f"<td class='mono'>{html.escape(str(m.get('reason_code') or ''))}</td>"
        f"<td class='mono'>{int(m.get('memory_bytes_before') or 0)} -&gt; {int(m.get('memory_bytes_after') or 0)} B</td>"
        f"<td class='mono'>{int(m.get('records_before') or 0)} -&gt; {int(m.get('records_after') or 0)}</td></tr>"
        for m in (data.get("memory_consolidations") or [])
    ) or "<tr><td colspan='5'>No memory consolidation cycles recorded yet.</td></tr>"

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <link rel="icon" href="data:image/svg+xml,%3Csvg%20xmlns%3D%22http%3A%2F%2Fwww.w3.org%2F2000%2Fsvg%22%20viewBox%3D%220%200%2032%2032%22%3E%3Crect%20width%3D%2232%22%20height%3D%2232%22%20rx%3D%227%22%20fill%3D%22%23114b3c%22%2F%3E%3Cpath%20d%3D%22M20.5%207.5a9%209%200%201%200%204%2014.5%207%207%200%200%201-4-14.5z%22%20fill%3D%22%23fff%22%2F%3E%3C%2Fsvg%3E" />
  <title>Cortensor Night Shift — Public Status</title>
  <style>
    :root {{ --bg:#f7f6f2; --surface:#fff; --ink:#161a1d; --muted:#56606a; --border:#d7d3c8; --accent:#114b3c; }}
    * {{ box-sizing: border-box; }}
    body {{ margin:0; background:var(--bg); color:var(--ink); font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; line-height:1.5; }}
    .wrap {{ max-width:960px; margin:0 auto; padding:24px 16px 48px; }}
    header {{ margin-bottom:22px; }}
    h1 {{ margin:0; font-size:clamp(1.5rem,3.6vw,2rem); letter-spacing:-0.02em; line-height:1.15; }}
    .sub {{ margin:4px 0 0; color:var(--muted); font-size:0.9rem; }}
    .grid {{ display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:12px; margin-bottom:18px; }}
    @media (max-width:640px) {{ .grid {{ grid-template-columns:repeat(2,minmax(0,1fr)); }} }}
    .kpi {{ background:var(--surface); border:1px solid var(--border); border-radius:14px; padding:14px 16px; }}
    .kpi .label {{ font-size:0.76rem; color:var(--muted); text-transform:uppercase; letter-spacing:0.04em; font-weight:600; }}
    .kpi .val {{ font-size:1.5rem; font-weight:750; margin-top:4px; font-variant-numeric:tabular-nums; letter-spacing:-0.01em; }}
    .card {{ background:var(--surface); border:1px solid var(--border); border-radius:16px; box-shadow:0 1px 2px rgba(22,26,29,0.04),0 8px 24px rgba(22,26,29,0.05); padding:18px 20px; margin-bottom:16px; overflow-x:auto; }}
    h2 {{ margin:0 0 10px; font-size:1.05rem; }}
    pre {{ white-space:pre-wrap; word-break:break-word; margin:0; font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; font-size:0.88rem; background:#faf9f5; padding:12px; border:1px solid var(--border); }}
    table {{ width:100%; border-collapse:collapse; font-size:0.88rem; }}
    th, td {{ text-align:left; padding:8px; border-bottom:1px solid var(--border); }}
    th {{ color:var(--muted); font-size:0.78rem; text-transform:uppercase; }}
    .banner {{ border:2px solid var(--accent); border-radius:14px; background:#eef5f1; padding:14px 18px; margin-bottom:18px; }}
    .banner.stale {{ border-color:#9b1c1c; background:#fbeeee; }}
    .banner .headline {{ font-size:1.08rem; font-weight:700; font-variant-numeric:tabular-nums; }}
    .banner .fine {{ font-size:0.84rem; color:var(--muted); margin-top:6px; }}
    .banner .dot {{ display:inline-block; width:10px; height:10px; border-radius:50%; background:var(--accent); margin-right:8px; vertical-align:middle; }}
    .banner.stale .dot {{ background:#9b1c1c; }}
    .chart {{ margin:0 0 14px; }}
    .chart figcaption {{ font-weight:600; font-size:0.92rem; margin-bottom:4px; }}
    .chart figcaption .sub {{ font-weight:400; margin-left:6px; }}
    .chart svg {{ width:100%; height:auto; display:block; background:#fcfbf8; border:1px solid var(--border); }}
    .chart svg text {{ font-size:11px; fill:var(--muted); font-family:ui-monospace,Menlo,Consolas,monospace; }}
    .legend {{ display:inline-flex; gap:10px; margin-left:10px; font-weight:400; font-size:0.82rem; }}
    .legend .key::before {{ content:""; display:inline-block; width:9px; height:9px; border-radius:50%; background:var(--c); margin-right:4px; }}
    .log {{ list-style:none; margin:0; padding:0; }}
    .log li {{ border-left:3px solid var(--accent); padding:4px 0 4px 14px; margin:0 0 14px; }}
    .log .when {{ font-size:0.8rem; color:var(--muted); }}
    .log p {{ margin:4px 0; font-size:0.9rem; }}
    .ok {{ color:var(--accent); }}
    .bad {{ color:#9b1c1c; }}
    .muted {{ color:var(--muted); }}
    .mono {{ font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; font-variant-numeric:tabular-nums; }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <h1>Cortensor Night Shift — Network Status</h1>
      <p class="sub">Updated {html.escape(_human_utc(data.get('generated_at')))} · PyClaw (OpenMinion) unattended monitor</p>
    </header>
{_render_unattended(data.get("unattended") or {})}
    <div class="grid">
      <div class="kpi"><div class="label">Collection uptime</div><div class="val">{data['uptime_pct']}%</div></div>
      <div class="kpi"><div class="label">Collections OK / Failed</div><div class="val">{data['collections_ok']} / {data['collections_failed']}</div></div>
      <div class="kpi"><div class="label">Avg collector latency</div><div class="val">{data['avg_collector_latency_ms']} ms</div></div>
      <div class="kpi"><div class="label">Portal requests this week</div><div class="val">{data['portal_requests_served_this_week']}</div></div>
      <div class="kpi"><div class="label">Process starts / In-loop recoveries</div><div class="val">{data.get('process_starts', 0)} / {data['restarts']}</div></div>
      <div class="kpi"><div class="label">Provider fallback switches</div><div class="val">{data['provider_fallback_switches']}</div></div>
    </div>

    <section class="card">
      <h2>Latest Grounded Morning Report ({rep_date})</h2>
      <pre>{rep_body}</pre>
    </section>

{_render_charts(data)}
{_render_portal_probe(data.get("portal_probe") or {})}
{_render_field_log(list(data.get("field_log") or []))}

    <section class="card">
      <h2>7-Day Run Timeline</h2>
      <table>
        <thead><tr><th>Date (UTC)</th><th>Collections OK</th><th>Failed</th><th>Morning report</th><th>Process starts</th><th>In-loop recoveries</th></tr></thead>
        <tbody>{timeline_rows}</tbody>
      </table>
    </section>

    <section class="card">
      <h2>Tracked Cortensor Signals</h2>
      <table>
        <thead><tr><th>Metric</th><th>Latest</th><th>Window Min .. Max</th><th>Samples</th></tr></thead>
        <tbody>{signal_rows}</tbody>
      </table>
    </section>

    <section class="card">
      <h2>What the agent did last night</h2>
      <p class="sub">{tl_meta}</p>
      <table>
        <thead><tr><th>Seq</th><th>Timestamp</th><th>Event</th><th>Summary</th><th>Status</th></tr></thead>
        <tbody>{tl_rows}</tbody>
      </table>
    </section>

    <section class="card">
      <h2>Recent Incidents &amp; Approval Gate</h2>
      <table>
        <thead><tr><th>ID</th><th>Metric</th><th>Status</th><th>Summary</th></tr></thead>
        <tbody>{inc_rows}</tbody>
      </table>
    </section>

    <section class="card">
      <h2>Approval History (Pending &amp; Decided)</h2>
      <p class="sub">{html.escape(approval_summary)}</p>
      <table>
        <thead><tr><th>Approval ID</th><th>State / Event</th><th>Timestamp</th><th>Outcome / Reason</th></tr></thead>
        <tbody>{app_rows}</tbody>
      </table>
    </section>

    <section class="card">
      <h2>Daily Memory Consolidation (memctl)</h2>
      <table>
        <thead><tr><th>Recorded At</th><th>Session</th><th>Result</th><th>DB Bytes</th><th>Records</th></tr></thead>
        <tbody>{mem_rows}</tbody>
      </table>
    </section>
  </div>
</body>
</html>"""


def write_status_page(
    *,
    db_path: Path,
    runs_dir: Path,
    out_dir: Path,
    automatic_restarts: int | None = None,
) -> dict[str, Any]:
    """Generate docs/status/index.html and docs/status/status.json."""
    data = collect_status_data(
        db_path=db_path, runs_dir=runs_dir, automatic_restarts=automatic_restarts
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "index.html").write_text(render_status_html(data), encoding="utf-8")
    (out_dir / "status.json").write_text(
        json.dumps(data, indent=2, ensure_ascii=True), encoding="utf-8"
    )
    return data
