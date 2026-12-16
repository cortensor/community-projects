"""End-to-end tests for the 7 locked HTTP endpoints of the Promise Ledger UI v2 server."""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any

from promise_ledger.jobs import WebAppContext
from promise_ledger.store import LedgerStore
from promise_ledger.web import create_server

_CORPUS = Path(__file__).resolve().parents[1] / "examples" / "corpus"


@contextmanager
def _ui_v2_server(tmp_path: Path) -> Iterator[tuple[str, str, WebAppContext]]:
    ctx = WebAppContext(
        data_dir=tmp_path / "data",
        outbox_dir=tmp_path / "outbox",
        corpus_dir=_CORPUS,
        ledger_name="default",
        default_as_of=date(2026, 12, 16),
    )
    server = create_server(ctx, host="127.0.0.1", port=0)
    port = int(server.server_address[1])
    base = f"http://127.0.0.1:{port}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(f"{base}/", timeout=5) as resp:
            html = resp.read().decode("utf-8")
        match = re.search(r'<meta\s+name="pl-token"\s+content="([^"]+)"', html)
        assert match is not None
        yield base, match.group(1), ctx
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _get_json(url: str) -> dict[str, Any]:
    with urllib.request.urlopen(url, timeout=5) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _post_json(base: str, path: str, token: str, payload: dict[str, Any]) -> dict[str, Any]:
    req = urllib.request.Request(
        f"{base}{path}",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Origin": base,
            "X-PL-Token": token,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _poll_job_until(
    base: str,
    job_id: str,
    *,
    stop_on_approval: bool = False,
) -> dict[str, Any]:
    for _ in range(120):
        snap = _get_json(f"{base}/api/jobs/{job_id}")
        if stop_on_approval and snap.get("pending_approval") is not None:
            return snap
        if snap["status"] in {"completed", "failed"}:
            return snap
        time.sleep(0.05)
    raise AssertionError(f"Job {job_id} timed out")


def test_ui_v2_seven_locked_endpoints_end_to_end(spaced_tmp_dir: Path) -> None:
    with _ui_v2_server(spaced_tmp_dir) as (base, token, ctx):
        # 1. GET /api/state
        state = _get_json(f"{base}/api/state?as_of=2026-12-16")
        assert state["ledger"]["chain_ok"] is True
        assert state["ledger"]["event_count"] == 11
        assert state["board"]["open_count"] == 4
        assert len(state["register"]) == 5
        assert len(state["fixtures"]) == 8

        # 2. GET /api/notes/2026-W51?quote=...
        q = urllib.parse.quote("freeze v2.4 API schema is still due 2026-12-11")
        note = _get_json(f"{base}/api/notes/2026-W51?quote={q}")
        assert note["on_disk"] == "verified"
        assert isinstance(note["span"], list) and len(note["span"]) == 2
        s0, s1 = note["span"]
        assert "freeze v2.4 API schema is still due 2026-12-11" in note["text"][s0:s1]

        # 3. POST /api/gate/preview across all 8 fixtures -> zero DB writes
        with LedgerStore(ctx.db_path) as st_before:
            seq_before = st_before.head_seq()
        for fid in range(1, 9):
            prev = _post_json(base, "/api/gate/preview", token, {"fixture_id": fid})
            assert prev["plan_hash"]
            assert len(prev["plan"]) >= 1
        with LedgerStore(ctx.db_path) as st_after:
            assert st_after.head_seq() == seq_before

        # 4a. POST /api/jobs nudge (deny -> 0 bytes written)
        job_deny = _post_json(
            base,
            "/api/jobs",
            token,
            {"kind": "nudge", "params": {"mode": "offline", "commitment_id": "c-01"}},
        )
        paused = _poll_job_until(base, job_deny["job_id"], stop_on_approval=True)
        apr = paused["pending_approval"]
        dec_deny = _post_json(
            base,
            f"/api/approvals/{apr['approval_id']}",
            token,
            {"decision": "deny", "args_sha256": apr["args_sha256"]},
        )
        assert dec_deny["allowed"] is False
        done_deny = _poll_job_until(base, job_deny["job_id"])
        assert done_deny["status"] == "completed"
        assert done_deny["result"]["allowed"] is False
        assert done_deny["result"]["outbox_files"] == []
        assert not (ctx.outbox_dir / "c-01.md").exists()

        # 4b. POST /api/jobs nudge (approve -> writes outbox/c-01.md)
        job_allow = _post_json(
            base,
            "/api/jobs",
            token,
            {"kind": "nudge", "params": {"mode": "offline", "commitment_id": "c-01"}},
        )
        paused2 = _poll_job_until(base, job_allow["job_id"], stop_on_approval=True)
        apr2 = paused2["pending_approval"]
        dec_allow = _post_json(
            base,
            f"/api/approvals/{apr2['approval_id']}",
            token,
            {"decision": "approve", "args_sha256": apr2["args_sha256"]},
        )
        assert dec_allow["allowed"] is True
        done_allow = _poll_job_until(base, job_allow["job_id"])
        assert done_allow["status"] == "completed"
        written = ctx.outbox_dir / "c-01.md"
        assert written.exists()
        assert hashlib.sha256(written.read_bytes()).hexdigest() == apr2["preview_sha256"]

        # 5. POST /api/jobs handover -> 4 == 4
        job_ho = _post_json(
            base,
            "/api/jobs",
            token,
            {"kind": "handover", "params": {"mode": "offline"}},
        )
        done_ho = _poll_job_until(base, job_ho["job_id"])
        assert done_ho["status"] == "completed"
        ho = done_ho["result"]
        assert ho["exported_records"] >= 4
        assert ho["target_active_count"] == 4
        assert ho["open_count"] == 4

        # 6. POST /api/jobs attribute (offline -> model_due None, l3b not_run)
        job_attr = _post_json(
            base,
            "/api/jobs",
            token,
            {"kind": "attribute", "params": {"mode": "offline"}},
        )
        done_attr = _poll_job_until(base, job_attr["job_id"])
        assert done_attr["status"] == "completed"
        rows = done_attr["result"]["rows"]
        assert len(rows) == 4
        assert all(r["model_due"] is None for r in rows)
        assert all(r["l3b_status"] == "not_run" for r in rows)
        assert all(r["verdict"] == "store_verified" for r in rows)

        # 7. POST /api/jobs ask (offline -> clean grounded answer)
        job_ask = _post_json(
            base,
            "/api/jobs",
            token,
            {
                "kind": "ask",
                "params": {
                    "mode": "offline",
                    "question": "Which due date is authoritative for c-01?",
                },
            },
        )
        done_ask = _poll_job_until(base, job_ask["job_id"])
        assert done_ask["status"] == "completed"
        ans = done_ask["result"]["final_text"]
        assert "2026-12-18" in ans and "2026-12-11" in ans
        assert "respond(" not in ans and "task_update" not in ans

        # 8. POST /api/reset restores seeded corpus and clears outbox
        rst = _post_json(base, "/api/reset", token, {})
        assert rst["ledger"]["event_count"] == 11
        assert rst["ledger"]["chain_ok"] is True
        assert rst["outbox"] == []
        assert not (ctx.outbox_dir / "c-01.md").exists()
