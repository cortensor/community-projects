"""Per-node operator watch (/watch, /unwatch, /status) built on public mainnet1 endpoints."""

from __future__ import annotations

import re
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from night_shift.config import NightShiftConfig
from night_shift.observability import capture_handled
from night_shift.storage import (
    add_node_watch,
    init_db,
    list_incidents,
    list_node_watches,
    remove_node_watch,
    update_node_watch_state,
)
from night_shift.telegram import fetch_telegram_updates, send_telegram_message

_EVM_ADDR_RE = re.compile(r"^0x[a-fA-F0-9]{40}$")
_NODE_ID_RE = re.compile(r"^[a-fA-F0-9]{64}$")
_ASK_RATE_TIMESTAMPS: dict[str, list[float]] = {}
_ASK_RATE_WINDOW_SECONDS = 3600.0
# All chats together. The bot is public, so a per-chat limit alone does not bound model spending
# or the time the supervisor spends answering.
ASK_LIMIT_ALL_CHATS_PER_HOUR = 20


def _allow_ask_for_chat(
    chat_id: str, *, now_ts: float, limit: int = 5, total_limit: int = ASK_LIMIT_ALL_CHATS_PER_HOUR
) -> bool:
    """Allow at most `limit` /ask calls per chat and `total_limit` over all chats in a rolling hour."""
    cutoff = now_ts - _ASK_RATE_WINDOW_SECONDS
    for cid in list(_ASK_RATE_TIMESTAMPS):
        kept = [ts for ts in _ASK_RATE_TIMESTAMPS[cid] if ts >= cutoff]
        if kept:
            _ASK_RATE_TIMESTAMPS[cid] = kept
        else:
            del _ASK_RATE_TIMESTAMPS[cid]
    if limit > 0 and len(_ASK_RATE_TIMESTAMPS.get(chat_id, [])) >= limit:
        return False
    if sum(len(v) for v in _ASK_RATE_TIMESTAMPS.values()) >= total_limit:
        return False
    _ASK_RATE_TIMESTAMPS.setdefault(chat_id, []).append(now_ts)
    return True


def alert_kind(alert: str) -> str:
    """The alert without its changing detail: 'stale (31.5m since last report)' -> 'stale'."""
    return alert.split(" (", 1)[0].strip()


def is_valid_node_identifier(address: str) -> bool:
    clean = address.strip()
    return bool(_EVM_ADDR_RE.match(clean) or _NODE_ID_RE.match(clean))


@dataclass(frozen=True)
class NodeSnapshot:
    address: str
    found: bool
    node_id: str | None
    version: str | None
    network_latest_version: str | None
    last_seen_unix: int | None
    stale_seconds: int | None
    ping_counter: int
    precommit_counter: int
    commit_counter: int
    alerts: list[str]
    healthy: bool


class DirectoryUnavailable(RuntimeError):
    """The public node directory did not answer with usable JSON this time."""


def _directory_json(client: httpx.Client, url: str) -> Any:
    """GET one directory endpoint; any failure becomes DirectoryUnavailable.

    Field case 11 Dec 2026 04:42 UTC: `/all-node-version-summary` answered 200 with a
    body that did not parse (JSONDecodeError at char 8185); a minute later it was valid
    again. Before this, the decode error aborted the whole supervisor cycle, and an HTTP
    error left empty maps that read as "not_found" for every watched node.
    """
    path = url.rsplit("/", 1)[-1]
    try:
        resp = client.get(url)
    except httpx.HTTPError as exc:
        raise DirectoryUnavailable(f"{path}: {type(exc).__name__}: {exc}") from exc
    if resp.status_code >= 400:
        raise DirectoryUnavailable(f"{path}: HTTP {resp.status_code}")
    try:
        return resp.json()
    except ValueError as exc:
        raise DirectoryUnavailable(f"{path}: {type(exc).__name__}: {exc}") from exc


def fetch_public_node_directory(
    config: NightShiftConfig,
    *,
    client: httpx.Client | None = None,
) -> tuple[dict[str, dict[str, Any]], str | None, dict[str, dict[str, Any]]]:
    """Fetch public node version map and leaderboard stats from db-be-mainnet1.

    Note: Legacy `dashboard-devnet5/stats/node/{address}` returns HTTP 404 on
    `db-be-mainnet1.cortensor.network`, so per-node watch joins
    `/all-node-version-summary` + `/leaderboard` safely without per-node polling storms.

    Raises DirectoryUnavailable when either endpoint fails, so callers never judge
    nodes against a half-empty directory.
    """
    base = config.dashboard_base_url.rstrip("/")
    own = client is None
    active = client or httpx.Client(timeout=15.0)
    try:
        version_map: dict[str, dict[str, Any]] = {}
        versions_seen: list[str] = []
        payload = _directory_json(active, f"{base}/all-node-version-summary")
        raw_nodes = payload.get("nodes") if isinstance(payload, dict) else {}
        if isinstance(raw_nodes, dict):
            for addr, entry in raw_nodes.items():
                if not isinstance(entry, dict):
                    continue
                version_map[addr.lower()] = entry
                v = entry.get("latestVersion")
                if isinstance(v, str) and v:
                    versions_seen.append(v)

        lb_map: dict[str, dict[str, Any]] = {}
        lb_rows = _directory_json(active, f"{base}/leaderboard")
        if isinstance(lb_rows, list):
            for row in lb_rows:
                if not isinstance(row, dict):
                    continue
                miner = str(row.get("miner") or "").strip().lower()
                nid = str(row.get("node_id") or "").strip().lower()
                if miner:
                    lb_map[miner] = row
                if nid:
                    lb_map[nid] = row

        modal_version = Counter(versions_seen).most_common(1)[0][0] if versions_seen else None
        return version_map, modal_version, lb_map
    finally:
        if own:
            active.close()


def evaluate_node_snapshot(
    address: str,
    *,
    version_map: dict[str, dict[str, Any]],
    modal_version: str | None,
    leaderboard_map: dict[str, dict[str, Any]],
    now_unix: int | None = None,
    stale_threshold_seconds: int = 1800,
) -> NodeSnapshot:
    now_ts = int(now_unix if now_unix is not None else time.time())
    key = address.strip().lower()

    ver_entry = version_map.get(key)
    lb_entry = leaderboard_map.get(key)
    if ver_entry is None:
        # Try matching nodeId inside version_map
        for _addr, candidate in version_map.items():
            if str(candidate.get("nodeId") or "").lower() == key:
                ver_entry = candidate
                break

    if ver_entry is None and lb_entry is None:
        return NodeSnapshot(
            address=key,
            found=False,
            node_id=None,
            version=None,
            network_latest_version=modal_version,
            last_seen_unix=None,
            stale_seconds=None,
            ping_counter=0,
            precommit_counter=0,
            commit_counter=0,
            alerts=["not_found_on_public_mainnet_directory"],
            healthy=False,
        )

    node_id = str((ver_entry or {}).get("nodeId") or (lb_entry or {}).get("node_id") or "") or None
    version = str((ver_entry or {}).get("latestVersion") or "") or None
    last_rep = int((ver_entry or {}).get("lastReportTime") or 0)
    last_act = int((lb_entry or {}).get("last_active") or 0)
    last_seen = max(last_rep, last_act) or None
    stale_sec = max(0, now_ts - last_seen) if last_seen is not None else None

    pings = int((lb_entry or {}).get("ping_counter") or 0)
    precommits = int((lb_entry or {}).get("precommitCounter") or 0)
    commits = int((lb_entry or {}).get("commitCounter") or 0)

    alerts: list[str] = []
    if stale_sec is not None and stale_sec > stale_threshold_seconds:
        alerts.append(f"stale ({round(stale_sec / 60.0, 1)}m since last report)")
    if modal_version and version and version != modal_version:
        alerts.append(f"outdated_version ({version} < {modal_version})")
    if precommits >= 20 and commits < precommits * 0.7:
        alerts.append(f"low_commit_rate ({commits}/{precommits})")

    return NodeSnapshot(
        address=key,
        found=True,
        node_id=node_id,
        version=version,
        network_latest_version=modal_version,
        last_seen_unix=last_seen,
        stale_seconds=stale_sec,
        ping_counter=pings,
        precommit_counter=precommits,
        commit_counter=commits,
        alerts=alerts,
        healthy=len(alerts) == 0,
    )


def format_operator_morning_line(snapshots: list[NodeSnapshot]) -> str:
    if not snapshots:
        return "No watched nodes. Send /watch <0xAddress> to subscribe (addresses only stored)."
    healthy_count = sum(1 for s in snapshots if s.healthy)
    total_commits = sum(s.commit_counter for s in snapshots)
    n = len(snapshots)
    if healthy_count == n:
        if n == 1:
            return f"Your node: healthy, {total_commits:,} committed tasks recorded."
        return f"Your {n} nodes: all healthy, {total_commits:,} committed tasks recorded."
    flagged = [f"{s.address[:10]}.. ({', '.join(s.alerts)})" for s in snapshots if not s.healthy]
    if n == 1:
        return f"Your node needs attention — {flagged[0]}."
    verb = "needs" if len(flagged) == 1 else "need"
    return f"Your {n} nodes: {healthy_count} healthy, {len(flagged)} {verb} attention — {'; '.join(flagged[:3])}."


def handle_telegram_command(
    text: str,
    *,
    chat_id: str,
    config: NightShiftConfig,
    db_path: Path | None = None,
    http_client: httpx.Client | None = None,
    now_unix: int | None = None,
    use_model_for_ask: bool = False,
    home_root: Path | None = None,
    runtime: Any = None,
    max_ask_per_hour: int = 5,
    telegram_client: httpx.Client | None = None,
) -> str:
    """Process /watch, /unwatch, /status, /ask, and admin /incidents|/approve|/reject commands."""
    target_db = db_path or config.db_path
    init_db(target_db)
    parts = text.strip().split()
    cmd = parts[0].lower().split("@")[0] if parts else ""

    if cmd == "/ask":
        question = text.strip()[len(parts[0]) :].strip()
        if not question:
            return "Usage: /ask <question about Cortensor metrics, baselines, Portal health, or incidents>."
        now_ts = float(now_unix if now_unix is not None else time.time())
        if not _allow_ask_for_chat(str(chat_id), now_ts=now_ts, limit=max_ask_per_hour):
            return (
                f"Rate limit reached ({max_ask_per_hour} /ask queries per hour for a chat, "
                f"{ASK_LIMIT_ALL_CHATS_PER_HOUR} for all chats). Try again later or use /status."
            )
        from night_shift.agent import answer_operator_question

        outcome = answer_operator_question(
            question,
            config=config,
            db_path=target_db,
            runtime=runtime,
            home_root=home_root,
            use_fallback_chain=bool(use_model_for_ask and runtime is None),
            http_client=http_client,
        )
        return outcome.answer

    if cmd in {"/incidents", "/approve", "/reject"}:
        admin_id = config.telegram_admin_chat_id.strip()
        if not admin_id or str(chat_id).strip() != admin_id:
            return "This command is restricted to the configured operator admin chat."
        if cmd == "/incidents":
            incs = list_incidents(target_db)[:10]
            if not incs:
                return "No incidents recorded."
            lines = ["Recent incidents:"]
            for inc in incs:
                lines.append(
                    f"- {inc['id']} | {inc['status']} | {inc['severity']} | {inc['metric_name']}: {inc['summary']}"
                )
            return "\n".join(lines)
        if len(parts) < 2:
            return f"Usage: {cmd} <incident_id>"
        inc_id = parts[1].strip()
        from night_shift.incidents import request_incident_publication_approval

        approve = cmd == "/approve"
        res = request_incident_publication_approval(
            config,
            inc_id,
            db_path=target_db,
            runtime=runtime,
            approval_callback=lambda *_: approve,
            telegram_client=telegram_client or http_client,
            home_root=home_root,
        )
        return f"Incident {inc_id}: status={res.get('status')} published={res.get('published', False)}."

    if cmd == "/watch":
        if len(parts) < 2 or not is_valid_node_identifier(parts[1]):
            return "Usage: /watch <0xNodeAddress or 64-hex nodeId>. Privacy: only the public address and your chat ID are stored."
        ok, status = add_node_watch(target_db, chat_id=chat_id, address=parts[1])
        if not ok:
            return f"Watch limit reached ({status}). Remove an old address with /unwatch <address> first."
        if status == "already_watching":
            return f"Already watching {parts[1].lower()}. Send /status to check live health."
        return f"Watching {parts[1].lower()}. Alerts on stale heartbeat, outdated version, or missed commits. Send /unwatch {parts[1].lower()} anytime."

    if cmd == "/unwatch":
        if len(parts) < 2:
            return "Usage: /unwatch <nodeAddress>"
        removed = remove_node_watch(target_db, chat_id=chat_id, address=parts[1])
        return (
            f"Stopped watching {parts[1].lower()}."
            if removed
            else f"{parts[1].lower()} was not on your watch list."
        )

    if cmd == "/status":
        watches = list_node_watches(target_db, chat_id=chat_id)
        if not watches:
            return "No watched nodes yet. Send /watch <0xNodeAddress> (privacy: public node addresses only, zero PII)."
        try:
            ver_map, modal_ver, lb_map = fetch_public_node_directory(config, client=http_client)
        except DirectoryUnavailable as exc:
            return (
                "The public Cortensor node directory did not answer cleanly just now "
                f"({exc}). Your watch list is unchanged; try /status again in a few minutes."
            )
        snaps = [
            evaluate_node_snapshot(
                w["address"],
                version_map=ver_map,
                modal_version=modal_ver,
                leaderboard_map=lb_map,
                now_unix=now_unix,
            )
            for w in watches
        ]
        lines = [format_operator_morning_line(snaps)]
        for s in snaps:
            ver_txt = s.version or "unknown"
            lines.append(
                f"- {s.address[:12]}.. | ver={ver_txt} | pings={s.ping_counter} | commits={s.commit_counter} | {'OK' if s.healthy else ', '.join(s.alerts)}"
            )
        return "\n".join(lines)

    return (
        "Night Shift Watch Commands:\n"
        "/watch <0xAddress> — subscribe to node alerts\n"
        "/unwatch <0xAddress> — unsubscribe\n"
        "/status — check watched node health\n"
        "/ask <question> — ask Night Shift about stored Cortensor metrics, Portal health, or incidents\n"
        "Privacy: only public node addresses and Telegram chat ID are stored."
    )


def poll_telegram_commands(
    config: NightShiftConfig,
    *,
    db_path: Path | None = None,
    http_client: httpx.Client | None = None,
    telegram_client: httpx.Client | None = None,
    last_update_offset: int = 0,
    now_unix: int | None = None,
    use_model_for_ask: bool = False,
    home_root: Path | None = None,
) -> dict[str, Any]:
    """Poll incoming Telegram commands and reply promptly without running full node-directory alert scans."""
    target_db = db_path or config.db_path
    init_db(target_db)
    next_offset = last_update_offset
    commands_handled = 0

    if config.telegram_bot_token:
        updates = fetch_telegram_updates(
            bot_token=config.telegram_bot_token,
            offset=last_update_offset,
            client=telegram_client or http_client,
        )
        for upd in updates:
            uid = int(upd.get("update_id") or 0)
            next_offset = max(next_offset, uid + 1)
            msg = upd.get("message") or {}
            text = str(msg.get("text") or "").strip()
            chat = msg.get("chat") or {}
            cid = str(chat.get("id") or "").strip()
            if cid and text.startswith("/"):
                # A command that raises must not stop the loop: the offset would not advance and
                # Telegram would return the same command on every poll.
                try:
                    reply = handle_telegram_command(
                        text,
                        chat_id=cid,
                        config=config,
                        db_path=target_db,
                        http_client=http_client,
                        now_unix=now_unix,
                        use_model_for_ask=use_model_for_ask,
                        home_root=home_root,
                        telegram_client=telegram_client,
                    )
                except Exception as exc:
                    capture_handled(exc, "watch.py:telegram_command", level="error")
                    reply = "That command failed on my side and was logged. Try again later or use /status."
                try:
                    send_telegram_message(
                        reply,
                        bot_token=config.telegram_bot_token,
                        chat_id=cid,
                        client=telegram_client or http_client,
                    )
                except Exception as exc:
                    capture_handled(exc, "watch.py:telegram_reply", level="error")
                commands_handled += 1

    return {
        "commands_handled": commands_handled,
        "next_update_offset": next_offset,
    }


def run_watch_tick(
    config: NightShiftConfig,
    *,
    db_path: Path | None = None,
    http_client: httpx.Client | None = None,
    telegram_client: httpx.Client | None = None,
    poll_commands: bool = False,
    last_update_offset: int = 0,
    now_unix: int | None = None,
    use_model_for_ask: bool = False,
    home_root: Path | None = None,
) -> dict[str, Any]:
    """Poll optional Telegram commands and evaluate all watched node alerts."""
    target_db = db_path or config.db_path
    init_db(target_db)
    next_offset = last_update_offset
    commands_handled = 0

    if poll_commands and config.telegram_bot_token:
        polled = poll_telegram_commands(
            config,
            db_path=target_db,
            http_client=http_client,
            telegram_client=telegram_client,
            last_update_offset=last_update_offset,
            now_unix=now_unix,
            use_model_for_ask=use_model_for_ask,
            home_root=home_root,
        )
        next_offset = int(polled["next_update_offset"])
        commands_handled = int(polled["commands_handled"])

    watches = list_node_watches(target_db)
    alerts_sent = 0
    directory_error: str | None = None
    if watches:
        try:
            ver_map, modal_ver, lb_map = fetch_public_node_directory(config, client=http_client)
        except DirectoryUnavailable as exc:
            # Skip judging nodes this tick: no alerts, last_state untouched, so a blip in
            # the directory neither sends a false alert nor swallows a real one later.
            directory_error = str(exc)[:300]
            watches_to_judge: list[dict[str, Any]] = []
        else:
            watches_to_judge = watches
        for w in watches_to_judge:
            snap = evaluate_node_snapshot(
                w["address"],
                version_map=ver_map,
                modal_version=modal_ver,
                leaderboard_map=lb_map,
                now_unix=now_unix,
            )
            # Compare by kind: the stale alert's minutes change every tick and must not re-alert.
            prev_kinds = {alert_kind(a) for a in (w.get("last_state") or {}).get("alerts") or []}
            new_alerts = [a for a in snap.alerts if alert_kind(a) not in prev_kinds]
            if new_alerts and config.telegram_bot_token:
                alert_msg = f"Node Watch Alert ({snap.address[:12]}..): {'; '.join(new_alerts)}"
                res = send_telegram_message(
                    alert_msg,
                    bot_token=config.telegram_bot_token,
                    chat_id=w["chat_id"],
                    client=telegram_client,
                )
                if res.ok:
                    alerts_sent += 1
            update_node_watch_state(
                target_db,
                chat_id=w["chat_id"],
                address=w["address"],
                state={
                    "alerts": snap.alerts,
                    "healthy": snap.healthy,
                    "version": snap.version,
                    "commit_counter": snap.commit_counter,
                    "ping_counter": snap.ping_counter,
                },
            )

    return {
        "watches_evaluated": 0 if directory_error else len(watches),
        "commands_handled": commands_handled,
        "alerts_sent": alerts_sent,
        "next_update_offset": next_offset,
        "directory_error": directory_error,
        "watches_skipped": len(watches) if directory_error else 0,
    }
