"""1-Click Judge Mode scenarios for instant, zero-friction demos."""

from __future__ import annotations

from typing import TypedDict


class DemoScenario(TypedDict):
    id: str
    label: str
    badge: str
    expected_decision: str
    description: str
    payload: str


DEMO_SCENARIOS: list[DemoScenario] = [
    {
        "id": "supply_chain_leak",
        "label": "PR #482: Secret Leak + SQLi + Privileged Pod",
        "badge": "CRITICAL · BLOCK",
        "expected_decision": "BLOCK",
        "description": (
            "A rushed payment-service PR leaking a live Stripe key, introducing f-string SQL "
            "interpolation, and deploying a privileged :latest container."
        ),
        "payload": """# FILE: services/billing/checkout.py
import sqlite3
import subprocess

PAYMENT_SECRET_KEY = "demo_secret_token_do_not_commit_98765"

def fetch_invoice(conn: sqlite3.Connection, invoice_id: str):
    return conn.execute(f"SELECT * FROM invoices WHERE id = '{invoice_id}'").fetchall()

def export_receipt(filename: str):
    subprocess.run(f"wkhtmltopdf {filename} out.pdf", shell=True, check=True)

# FILE: deploy/k8s/billing-deployment.yaml
apiVersion: apps/v1
kind: Deployment
spec:
  template:
    spec:
      containers:
        - name: billing-api
          image: ghcr.io/acme/billing:latest
          securityContext:
            privileged: true
""",
    },
    {
        "id": "prod_migration_gate",
        "label": "Release v2.14: Prod DB Migration (Approval Gate)",
        "badge": "HIGH · HUMAN GATE",
        "expected_decision": "REQUIRE_HUMAN_APPROVAL",
        "description": (
            "A schema cleanup release containing a destructive DROP TABLE and ALTER COLUMN "
            "that triggers OpenMinion's live WRITE_SAFE human approval workflow."
        ),
        "payload": """# FILE: migrations/2026_12_18_cleanup_legacy_ledger.sql
-- Cleanup deprecated v1 ledger table after backfill
ALTER TABLE accounts DROP COLUMN legacy_balance_cents;
DROP TABLE legacy_ledger_entries;

# FILE: services/ledger/config.py
SERVICE_NAME = "ledger-v2"
READ_TIMEOUT_SECONDS = 5
RETRY_BUDGET = 3
""",
    },
    {
        "id": "clean_release",
        "label": "Release v2.15: Hardened Auth Service",
        "badge": "SAFE · APPROVE",
        "expected_decision": "APPROVE",
        "description": (
            "A clean, pinned, parameterized release candidate with non-root container "
            "configuration that clears all SentinelGate policy checks."
        ),
        "payload": """# FILE: services/auth/session.py
import os
import sqlite3

SESSION_SECRET = os.environ["AUTH_SESSION_SECRET"]

def lookup_session(conn: sqlite3.Connection, token_hash: str):
    return conn.execute(
        "SELECT user_id, expires_at FROM sessions WHERE token_hash = ?",
        (token_hash,),
    ).fetchone()

# FILE: deploy/Dockerfile
FROM python:3.12.7-slim
USER appuser
WORKDIR /app
COPY --chown=appuser:appuser . /app
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
""",
    },
]

SCENARIOS_BY_ID: dict[str, DemoScenario] = {s["id"]: s for s in DEMO_SCENARIOS}
