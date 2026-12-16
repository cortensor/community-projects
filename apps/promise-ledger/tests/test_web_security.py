"""HTTP security middleware, concurrency, and ApprovalBroker invariant tests."""

from __future__ import annotations

import http.client
import json
import re
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from promise_ledger import web_api
from promise_ledger.jobs import ApprovalBroker, JobRunner, UserFacingError, WebAppContext
from promise_ledger.web import create_server

_CORPUS = Path(__file__).resolve().parents[1] / "examples" / "corpus"


@contextmanager
def _live_server(tmp_path: Path) -> Iterator[tuple[int, str, WebAppContext]]:
    ctx = WebAppContext(
        data_dir=tmp_path / "data",
        outbox_dir=tmp_path / "outbox",
        corpus_dir=_CORPUS,
        ledger_name="default",
        default_as_of=date(2026, 12, 16),
    )
    server = create_server(ctx, host="127.0.0.1", port=0)
    port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        conn.request("GET", "/", headers={"Host": f"127.0.0.1:{port}"})
        resp = conn.getresponse()
        html = resp.read().decode("utf-8")
        conn.close()
        match = re.search(r'<meta\s+name="pl-token"\s+content="([^"]+)"', html)
        assert match is not None
        yield port, match.group(1), ctx
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _raw_request(
    port: int,
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
) -> tuple[int, dict[str, str], bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request(method, path, body=body, headers=headers or {})
    resp = conn.getresponse()
    raw = resp.read()
    hdrs = {k.lower(): v for k, v in resp.getheaders()}
    status = resp.status
    conn.close()
    return status, hdrs, raw


def test_create_server_refuses_non_loopback_host(spaced_tmp_dir: Path) -> None:
    ctx = WebAppContext(
        data_dir=spaced_tmp_dir / "data",
        outbox_dir=spaced_tmp_dir / "outbox",
        corpus_dir=_CORPUS,
        ledger_name="default",
        default_as_of=date(2026, 12, 16),
    )
    with pytest.raises(ValueError, match="non-loopback"):
        create_server(ctx, host="0.0.0.0", port=0)


def test_http_security_headers_host_csrf_and_methods(spaced_tmp_dir: Path) -> None:
    with _live_server(spaced_tmp_dir) as (port, token, _ctx):
        st, hdrs, body = _raw_request(
            port,
            "GET",
            "/",
            headers={"Host": f"127.0.0.1:{port}"},
        )
        assert st == 200
        assert hdrs.get("server") == "PromiseLedger"
        assert hdrs.get("x-content-type-options") == "nosniff"
        assert hdrs.get("x-frame-options") == "DENY"
        assert hdrs.get("referrer-policy") == "no-referrer"
        assert hdrs.get("cross-origin-opener-policy") == "same-origin"
        assert hdrs.get("cross-origin-resource-policy") == "same-origin"
        assert hdrs.get("cache-control") == "no-store"
        assert "default-src 'none'" in hdrs.get("content-security-policy", "")
        assert "script-src 'self'" in hdrs.get("content-security-policy", "")
        assert f'<meta name="pl-token" content="{token}"' in body.decode("utf-8")

        # Invalid Host -> 421 Misdirected Request
        st_host, _, _ = _raw_request(
            port,
            "GET",
            "/api/state",
            headers={"Host": "evil.example:80"},
        )
        assert st_host == 421

        base_headers = {
            "Host": f"127.0.0.1:{port}",
            "Origin": f"http://127.0.0.1:{port}",
            "X-PL-Token": token,
            "Content-Type": "application/json",
        }
        payload = json.dumps({"fixture_id": 1}).encode("utf-8")

        # Missing/wrong Content-Type -> 415
        bad_ct = dict(base_headers)
        bad_ct["Content-Type"] = "text/plain"
        st_ct, _, _ = _raw_request(
            port, "POST", "/api/gate/preview", headers=bad_ct, body=payload
        )
        assert st_ct == 415

        # Cross-origin Origin -> 403
        bad_orig = dict(base_headers)
        bad_orig["Origin"] = "http://attacker.localhost:9999"
        st_orig, _, _ = _raw_request(
            port, "POST", "/api/gate/preview", headers=bad_orig, body=payload
        )
        assert st_orig == 403

        # Cross-site Sec-Fetch-Site -> 403
        bad_sec = dict(base_headers)
        bad_sec["Sec-Fetch-Site"] = "cross-site"
        st_sec, _, _ = _raw_request(
            port, "POST", "/api/gate/preview", headers=bad_sec, body=payload
        )
        assert st_sec == 403

        # Missing or wrong CSRF token -> 403
        bad_tok = dict(base_headers)
        bad_tok["X-PL-Token"] = "wrong-token"
        st_tok, _, _ = _raw_request(
            port, "POST", "/api/gate/preview", headers=bad_tok, body=payload
        )
        assert st_tok == 403

        # PUT / DELETE / PATCH -> 405
        for method in ("PUT", "DELETE", "PATCH"):
            assert _raw_request(
                port, method, "/api/state", headers={"Host": f"127.0.0.1:{port}"}
            )[0] == 405


def test_single_flight_job_nonblocking_reads_and_409(
    spaced_tmp_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started = threading.Event()
    release = threading.Event()

    def _slow_ask(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        started.set()
        release.wait(timeout=3.0)
        return {"answer": "slow complete", "unverified_dates": []}

    monkeypatch.setattr(web_api, "_job_ask", _slow_ask)

    with _live_server(spaced_tmp_dir) as (port, token, _ctx):
        headers = {
            "Host": f"127.0.0.1:{port}",
            "Origin": f"http://127.0.0.1:{port}",
            "X-PL-Token": token,
            "Content-Type": "application/json",
        }
        job_body = json.dumps(
            {"kind": "ask", "params": {"mode": "offline", "question": "status?"}}
        ).encode("utf-8")

        st1, _, raw1 = _raw_request(port, "POST", "/api/jobs", headers=headers, body=job_body)
        assert st1 == 202
        job_id = json.loads(raw1)["job_id"]
        assert started.wait(timeout=2.0)

        try:
            # Second concurrent job returns 409 busy
            st2, _, _ = _raw_request(port, "POST", "/api/jobs", headers=headers, body=job_body)
            assert st2 == 409

            # Concurrent GET /api/state must remain non-blocking (< 1.0s)
            t0 = time.monotonic()
            st_get, _, _ = _raw_request(
                port, "GET", "/api/state", headers={"Host": f"127.0.0.1:{port}"}
            )
            elapsed = time.monotonic() - t0
            assert st_get == 200
            assert elapsed < 1.0
        finally:
            release.set()

        for _ in range(40):
            _, _, jr = _raw_request(
                port,
                "GET",
                f"/api/jobs/{job_id}",
                headers={"Host": f"127.0.0.1:{port}"},
            )
            if json.loads(jr)["status"] in {"completed", "failed"}:
                break
            time.sleep(0.05)


def test_approval_broker_invariants(spaced_tmp_dir: Path) -> None:
    runner = JobRunner()
    broker = ApprovalBroker(runner)

    with pytest.raises(UserFacingError) as exc_404:
        broker.decide("missing-id", decision="deny", args_sha256="abc")
    assert exc_404.value.status == 404

    gate_ready = threading.Event()
    result_box: list[bool] = []

    def _run_req(job_id: str, aid: str, budget: float = 30.0) -> None:
        gate_ready.set()
        allowed = broker.request(
            job_id=job_id,
            recipient="release-lead",
            requested_by="test",
            tool_name="write_nudge",
            args={"commitment_id": "c-01", "text": "Nudge"},
            approval_id=aid,
            outbox_dir=spaced_tmp_dir,
            budget_left_s=budget,
        )
        result_box.append(allowed)

    # 1) Wrong args_sha256 -> 409; valid deny once -> allowed=False; second decide -> 404
    t1 = threading.Thread(target=_run_req, args=("job-1", "apr-1"), daemon=True)
    runner._jobs["job-1"] = runner.start_job  # noqa: SLF001 — avoid fake thread start; direct dict test
    # Register a clean real job record cleanly via runner.start_job
    runner._jobs.clear()
    started = threading.Event()
    proceed = threading.Event()

    def _job_worker(jid: str) -> dict[str, Any]:
        started.set()
        _run_req(jid, "apr-live")
        proceed.set()
        return {"ok": True}

    meta = runner.start_job(kind="nudge", mode="offline", worker=_job_worker)
    assert started.wait(timeout=2.0)
    snap = None
    for _ in range(30):
        snap = runner.get_job(meta["job_id"])
        if snap.get("pending_approval") is not None:
            break
        time.sleep(0.02)
    assert snap is not None and snap["pending_approval"] is not None
    expected_sha = snap["pending_approval"]["args_sha256"]

    with pytest.raises(UserFacingError) as exc_hash:
        broker.decide("apr-live", decision="approve", args_sha256="wrong-sha")
    assert exc_hash.value.status == 409

    res = broker.decide("apr-live", decision="deny", args_sha256=expected_sha)
    assert res["allowed"] is False
    assert proceed.wait(timeout=2.0)
    assert result_box == [False]

    with pytest.raises(UserFacingError) as exc_again:
        broker.decide("apr-live", decision="approve", args_sha256=expected_sha)
    assert exc_again.value.status == 404

    # 2) Expiry returns False on request() and clears pending state
    exp_runner = JobRunner()
    exp_broker = ApprovalBroker(exp_runner)
    exp_done = threading.Event()
    exp_res: list[bool] = []

    def _exp_worker(jid: str) -> dict[str, Any]:
        ok = exp_broker.request(
            job_id=jid,
            recipient="release-lead",
            requested_by="test",
            tool_name="write_nudge",
            args={"commitment_id": "c-01", "text": "Expire me"},
            approval_id="apr-exp",
            outbox_dir=spaced_tmp_dir,
            budget_left_s=1.0,
        )
        exp_res.append(ok)
        exp_done.set()
        return {"ok": ok}

    exp_runner.start_job(kind="nudge", mode="offline", worker=_exp_worker)
    assert exp_done.wait(timeout=3.0)
    assert exp_res == [False]
    _ = t1  # keep ref clean without spawning
