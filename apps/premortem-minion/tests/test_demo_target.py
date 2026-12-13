"""Tests verifying all 4 intentional bugs in PulsePayApp before and after patching."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import threading

import httpx

from premortem_minion.demo_target.billing_api import (
    PulsePayApp,
    create_in_process_transport,
    load_app_from_file,
)
from premortem_minion.providers import _build_surgical_patch


def _run_concurrent_charge_burst(app: PulsePayApp, count: int = 4) -> list[int]:
    transport = create_in_process_transport(app)
    barrier = threading.Barrier(count)

    def _post() -> int:
        barrier.wait(timeout=3.0)
        with httpx.Client(transport=transport, base_url="http://127.0.0.1:8000") as client:
            resp = client.post(
                "/charges",
                json={"idempotency_key": "idem_test_burst", "amount_cents": 1500},
            )
            return resp.status_code

    with ThreadPoolExecutor(max_workers=count) as pool:
        return [f.result(timeout=5.0) for f in [pool.submit(_post) for _ in range(count)]]


def test_unpatched_demo_target_reproduces_all_four_bugs() -> None:
    app = PulsePayApp()

    # Bug 1: Division by zero on empty items
    s1, _, b1 = app.handle_request(
        "POST", "/orders/quote", json.dumps({"items": [], "discount_pct": 10}).encode()
    )
    assert s1 == 500
    assert json.loads(b1)["exception_type"] == "ZeroDivisionError"

    # Bug 2: Null webhook data dereference
    s2, _, _ = app.handle_request(
        "POST",
        "/webhooks/payment",
        json.dumps({"event": "payment.succeeded", "data": None}).encode(),
    )
    assert s2 == 500

    # Bug 3: Negative refund accepted and inflates balance
    initial_balance = app.balance_cents
    s3, _, _ = app.handle_request(
        "POST",
        "/refunds",
        json.dumps({"order_id": "ord_1", "amount_cents": -5000}).encode(),
    )
    assert s3 == 200
    assert app.balance_cents == initial_balance + 5000

    # Bug 4: Concurrent replay double/multi-charge
    codes = _run_concurrent_charge_burst(app, count=3)
    assert codes.count(200) > 1
    assert len(app.charges) > 1


def test_patched_demo_target_resolves_all_four_bugs(tmp_path: Path) -> None:
    src_file = (
        Path(__file__).resolve().parents[1]
        / "src"
        / "premortem_minion"
        / "demo_target"
        / "billing_api.py"
    )
    patched_code = _build_surgical_patch(src_file.read_text(encoding="utf-8"))
    patched_file = tmp_path / "billing_api.py"
    patched_file.write_text(patched_code, encoding="utf-8")

    app = load_app_from_file(patched_file)

    # Fix 1: Safe 400 on empty items
    s1, _, _ = app.handle_request(
        "POST", "/orders/quote", json.dumps({"items": [], "discount_pct": 10}).encode()
    )
    assert s1 == 400

    # Fix 2: Safe 400 on null webhook data
    s2, _, _ = app.handle_request(
        "POST",
        "/webhooks/payment",
        json.dumps({"event": "payment.succeeded", "data": None}).encode(),
    )
    assert s2 == 400

    # Fix 3: Safe 400 on negative refund and balance unchanged
    initial_balance = app.balance_cents
    s3, _, _ = app.handle_request(
        "POST",
        "/refunds",
        json.dumps({"order_id": "ord_1", "amount_cents": -5000}).encode(),
    )
    assert s3 == 400
    assert app.balance_cents == initial_balance

    # Fix 4: Mutex ensures only 1 charge succeeds and others return 409
    codes = _run_concurrent_charge_burst(app, count=3)
    assert codes.count(200) == 1
    assert codes.count(409) == 2
    assert len(app.charges) == 1

