"""ProofCron-style pre-run commitment, deterministic endpoint invariants, and signed receipt ledger."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from .models import (
    InvariantCheckResult,
    InvariantReport,
    ProbeSnapshot,
    ProbeTarget,
    SignedReceipt,
)

GENESIS_HASH = "0" * 64
_DEFAULT_DEV_SIGNING_KEY = "cronproof-minion-local-dev-key-v1"


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compute_pre_run_commitment(
    target: ProbeTarget,
    *,
    run_id: str,
    scheduled_at_utc: str,
) -> str:
    """Commit target URL, expected contract, and run_id BEFORE network observation begins."""
    payload = {
        "schema": "cronproof.pre_run_commitment.v1",
        "run_id": run_id,
        "scheduled_at_utc": scheduled_at_utc,
        "target": {
            "name": target.name,
            "url": target.url,
            "expected_status": target.expected_status,
            "required_json_keys": list(target.required_json_keys),
            "max_latency_ms": target.max_latency_ms,
            "max_age_seconds": target.max_age_seconds,
        },
    }
    return sha256_text(canonical_json(payload))


def _parse_iso_utc(raw: str) -> datetime | None:
    text = str(raw or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def evaluate_invariants(
    target: ProbeTarget,
    snapshot: ProbeSnapshot,
    *,
    pre_run_commitment_sha256: str,
    now_utc: datetime | None = None,
) -> InvariantReport:
    """Evaluate deterministic ProofCron invariants against observed HTTP probe evidence."""
    now = now_utc or datetime.now(timezone.utc)
    checks: list[InvariantCheckResult] = []
    retryable = False

    # 1. HTTP status check
    status = snapshot.get_status
    if status == target.expected_status and snapshot.get_ok:
        checks.append(
            InvariantCheckResult(
                name="http_status_match",
                passed=True,
                detail=f"GET returned expected HTTP {status}",
                severity="info",
            )
        )
    else:
        if status in {429, 502, 503, 504} or status is None:
            retryable = True
        checks.append(
            InvariantCheckResult(
                name="http_status_match",
                passed=False,
                detail=(
                    f"GET returned HTTP {status} (expected {target.expected_status})"
                    + (" [retryable transient status]" if retryable else "")
                ),
                severity="critical" if not retryable else "high",
            )
        )

    # 2. Non-empty substantive body (catches HTTP 200 + empty or '{}' payload)
    stripped_preview = snapshot.body_preview.strip()
    non_empty_ok = snapshot.body_bytes > 0 and stripped_preview not in {"", "{}", "[]", "null"}
    checks.append(
        InvariantCheckResult(
            name="non_empty_body",
            passed=non_empty_ok,
            detail=(
                f"Body has {snapshot.body_bytes} bytes"
                if non_empty_ok
                else f"Silent empty/stub body ({snapshot.body_bytes} bytes, preview={stripped_preview!r})"
            ),
            severity="critical" if not non_empty_ok else "info",
        )
    )

    # 3. Valid JSON object payload (catches HTTP 200 text/plain 'OK' or HTML error pages)
    json_ok = isinstance(snapshot.parsed_json, dict)
    checks.append(
        InvariantCheckResult(
            name="valid_json_object",
            passed=json_ok,
            detail=(
                f"Valid JSON object with keys={sorted(snapshot.parsed_json.keys())}"
                if json_ok and snapshot.parsed_json is not None
                else (
                    f"Response is not a JSON object (content_type={snapshot.content_type!r}, "
                    f"preview={stripped_preview[:80]!r})"
                )
            ),
            severity="critical" if not json_ok else "info",
        )
    )

    # 4. Required JSON keys present and populated
    missing_or_empty: list[str] = []
    if json_ok and snapshot.parsed_json is not None:
        for key in target.required_json_keys:
            val = snapshot.parsed_json.get(key)
            if val is None or val == "" or val == [] or val == {}:
                missing_or_empty.append(key)
    else:
        missing_or_empty = list(target.required_json_keys)

    keys_ok = len(missing_or_empty) == 0
    checks.append(
        InvariantCheckResult(
            name="required_json_keys",
            passed=keys_ok,
            detail=(
                f"All required keys present: {target.required_json_keys}"
                if keys_ok
                else f"Missing or empty required JSON keys: {missing_or_empty}"
            ),
            severity="high" if not keys_ok else "info",
        )
    )

    # 5. Freshness SLA on updated_at (if required or present)
    raw_updated = (
        snapshot.parsed_json.get("updated_at")
        if isinstance(snapshot.parsed_json, dict)
        else None
    )
    if "updated_at" in target.required_json_keys or raw_updated is not None:
        parsed_ts = _parse_iso_utc(str(raw_updated or ""))
        if parsed_ts is None:
            checks.append(
                InvariantCheckResult(
                    name="freshness_sla",
                    passed=False,
                    detail=f"Missing or unparseable ISO-8601 updated_at={raw_updated!r}",
                    severity="high",
                )
            )
        else:
            age_s = max(0, int((now - parsed_ts).total_seconds()))
            fresh_ok = age_s <= target.max_age_seconds
            checks.append(
                InvariantCheckResult(
                    name="freshness_sla",
                    passed=fresh_ok,
                    detail=(
                        f"Payload freshness {age_s}s <= SLA {target.max_age_seconds}s"
                        if fresh_ok
                        else f"Stale payload: updated_at is {age_s}s old (SLA <= {target.max_age_seconds}s)"
                    ),
                    severity="high" if not fresh_ok else "info",
                )
            )

    # 6. Latency budget
    latency_ok = snapshot.latency_ms <= target.max_latency_ms
    checks.append(
        InvariantCheckResult(
            name="latency_budget",
            passed=latency_ok,
            detail=(
                f"Latency {snapshot.latency_ms}ms <= {target.max_latency_ms}ms"
                if latency_ok
                else f"Latency {snapshot.latency_ms}ms exceeded budget {target.max_latency_ms}ms"
            ),
            severity="warning" if not latency_ok else "info",
        )
    )

    # 7. HEAD probe observation (advisory for OpenMinion #1025 duplicate Content-Length)
    if snapshot.head_error:
        checks.append(
            InvariantCheckResult(
                name="head_probe_hygiene",
                passed=False,
                detail=f"HEAD probe fault captured safely: {snapshot.head_error}",
                severity="warning",
            )
        )
    else:
        checks.append(
            InvariantCheckResult(
                name="head_probe_hygiene",
                passed=True,
                detail=f"HEAD probe returned HTTP {snapshot.head_status}",
                severity="info",
            )
        )

    # Core invariants determine hard pass/fail; head_probe_hygiene is advisory unless GET failed
    hard_failed = [
        c.name for c in checks if not c.passed and c.name != "head_probe_hygiene"
    ]
    all_failed = [c.name for c in checks if not c.passed]
    all_passed = len(hard_failed) == 0

    # Silent failure: HTTP returned expected 200 OK, yet payload/schema/freshness invariants failed!
    silent_failure = (
        status == target.expected_status
        and snapshot.get_ok
        and len(hard_failed) > 0
    )

    return InvariantReport(
        target_name=target.name,
        url=target.url,
        pre_run_commitment_sha256=pre_run_commitment_sha256,
        all_passed=all_passed,
        silent_failure_detected=silent_failure,
        retryable=retryable,
        failed_invariants=all_failed,
        checks=checks,
    )


def _signing_key_bytes(signing_key: str | None = None) -> bytes:
    raw = signing_key or os.environ.get("CRONPROOF_SIGNING_KEY") or _DEFAULT_DEV_SIGNING_KEY
    return raw.encode("utf-8")


def _receipt_body_dict(receipt: SignedReceipt) -> dict[str, Any]:
    return {
        "receipt_id": receipt.receipt_id,
        "run_id": receipt.run_id,
        "target_name": receipt.target_name,
        "url": receipt.url,
        "timestamp_utc": receipt.timestamp_utc,
        "pre_run_commitment_sha256": receipt.pre_run_commitment_sha256,
        "observation_sha256": receipt.observation_sha256,
        "verdict_status": receipt.verdict_status,
        "all_passed": receipt.all_passed,
        "silent_failure_detected": receipt.silent_failure_detected,
        "previous_receipt_hash": receipt.previous_receipt_hash,
    }


def compute_observation_sha256(snapshot: ProbeSnapshot, report: InvariantReport) -> str:
    return sha256_text(
        canonical_json(
            {
                "snapshot": snapshot.model_dump(mode="json"),
                "invariants": report.model_dump(mode="json"),
            }
        )
    )


class ReceiptLedger:
    """Append-only, hash-chained, HMAC-SHA256-signed ProofCron receipt ledger."""

    def __init__(self, path: str | Path, *, signing_key: str | None = None) -> None:
        self.path = Path(path)
        self._signing_key = _signing_key_bytes(signing_key)

    def _last_hash(self) -> str:
        if not self.path.exists():
            return GENESIS_HASH
        lines = [ln.strip() for ln in self.path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if not lines:
            return GENESIS_HASH
        last = json.loads(lines[-1])
        return str(last.get("receipt_hash") or GENESIS_HASH)

    def append(
        self,
        *,
        run_id: str,
        snapshot: ProbeSnapshot,
        report: InvariantReport,
        verdict_status: str,
        timestamp_utc: str | None = None,
    ) -> SignedReceipt:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        prev_hash = self._last_hash()
        ts = timestamp_utc or datetime.now(timezone.utc).isoformat()
        obs_hash = compute_observation_sha256(snapshot, report)
        receipt_id = f"rcpt_{uuid4().hex[:12]}"

        body = {
            "receipt_id": receipt_id,
            "run_id": run_id,
            "target_name": report.target_name,
            "url": report.url,
            "timestamp_utc": ts,
            "pre_run_commitment_sha256": report.pre_run_commitment_sha256,
            "observation_sha256": obs_hash,
            "verdict_status": verdict_status,
            "all_passed": report.all_passed,
            "silent_failure_detected": report.silent_failure_detected,
            "previous_receipt_hash": prev_hash,
        }
        canonical = canonical_json(body)
        receipt_hash = sha256_text(canonical)
        signature = hmac.new(self._signing_key, receipt_hash.encode("utf-8"), hashlib.sha256).hexdigest()

        receipt = SignedReceipt(
            **body,
            receipt_hash=receipt_hash,
            signature_hmac_sha256=signature,
        )
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(canonical_json(receipt.model_dump(mode="json")) + "\n")
        return receipt

    def verify(self) -> tuple[bool, int, list[str]]:
        """Verify hash chain continuity, digest integrity, and HMAC signatures."""
        if not self.path.exists():
            return False, 0, [f"Ledger file not found: {self.path}"]
        raw_lines = [ln.strip() for ln in self.path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if not raw_lines:
            return True, 0, []

        errors: list[str] = []
        expected_prev = GENESIS_HASH
        for idx, line in enumerate(raw_lines):
            try:
                data = json.loads(line)
                receipt = SignedReceipt.model_validate(data)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"Line {idx + 1}: invalid receipt JSON ({exc})")
                continue

            if receipt.previous_receipt_hash != expected_prev:
                errors.append(
                    f"Line {idx + 1} ({receipt.receipt_id}): chain break "
                    f"(expected prev={expected_prev[:12]}, got={receipt.previous_receipt_hash[:12]})"
                )

            recomputed_hash = sha256_text(canonical_json(_receipt_body_dict(receipt)))
            if receipt.receipt_hash != recomputed_hash:
                errors.append(
                    f"Line {idx + 1} ({receipt.receipt_id}): receipt_hash mismatch (tampering detected)"
                )

            expected_sig = hmac.new(
                self._signing_key,
                receipt.receipt_hash.encode("utf-8"),
                hashlib.sha256,
            ).hexdigest()
            if not hmac.compare_digest(receipt.signature_hmac_sha256, expected_sig):
                errors.append(
                    f"Line {idx + 1} ({receipt.receipt_id}): HMAC-SHA256 signature invalid"
                )

            expected_prev = receipt.receipt_hash

        return len(errors) == 0, len(raw_lines), errors
