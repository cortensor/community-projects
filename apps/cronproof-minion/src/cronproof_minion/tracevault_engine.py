"""TraceVault-style bidirectional compaction & reverse claim-grounding auditor."""

from __future__ import annotations

import re

from .models import (
    GroundingAuditReport,
    GroundingFinding,
    IncidentVerdict,
    InvariantReport,
    ProbeSnapshot,
    SignedReceipt,
)

# Positive health/completion claims that MUST be grounded in all_passed=True evidence
_POSITIVE_HEALTH_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "endpoint_healthy_claim",
        re.compile(
            r"\b(?:is\s+healthy|remains\s+healthy|fully\s+healthy|operating\s+normally|"
            r"operational\s+and\s+healthy|status\s+healthy)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "all_invariants_passed_claim",
        re.compile(
            r"\b(?:all\s+(?:invariants|checks)\s+passed|zero\s+(?:errors|failures|violations)|"
            r"no\s+(?:errors|failures|issues|violations)\s+(?:detected|found|observed))\b",
            re.IGNORECASE,
        ),
    ),
    (
        "valid_json_claim",
        re.compile(
            r"\b(?:valid\s+json(?:\s+payload|\s+body)?\s+(?:received|verified|returned))\b",
            re.IGNORECASE,
        ),
    ),
    (
        "fresh_data_claim",
        re.compile(
            r"\b(?:data\s+is\s+fresh|within\s+freshness\s+sla|up\s+to\s+date)\b",
            re.IGNORECASE,
        ),
    ),
]

_HTTP_CODE_RE = re.compile(r"\bHTTP\s+(\d{3})\b", re.IGNORECASE)
_HEX_PREFIX_RE = re.compile(r"\b([0-9a-f]{12,64})\b", re.IGNORECASE)


def audit_handoff_grounding(
    *,
    probe: ProbeSnapshot,
    invariants: InvariantReport,
    receipt: SignedReceipt,
    verdict: IncidentVerdict,
) -> GroundingAuditReport:
    """Audit an IncidentVerdict + handoff_summary bidirectionally against raw tool evidence.

    1. Forward check: verifies critical observed boundary facts (HTTP status, receipt hash
       prefix, hard-failed invariants, silent failure signal) were NOT dropped during
       agent handoff/compaction.
    2. Reverse check: verifies every positive health/pass claim, cited HTTP code, and
       cited receipt prefix in the verdict/summary is actually supported by observed evidence.
    """
    combined_text = "\n".join(
        [
            verdict.handoff_summary,
            verdict.root_cause,
            verdict.recommended_action,
            *verdict.evidence_citations,
        ]
    )
    lower_text = combined_text.lower()
    findings: list[GroundingFinding] = []

    # --- Direction 1: Forward Fact Preservation ---
    critical_facts: list[tuple[str, bool, str]] = []

    if probe.get_status is not None:
        status_str = str(probe.get_status)
        critical_facts.append(
            (
                f"http_status={status_str}",
                status_str in combined_text,
                f"Observed HTTP status {status_str} omitted from handoff summary/citations",
            )
        )

    expected_prefix = receipt.receipt_hash[:12]
    prefix_present = (
        receipt.receipt_hash[:8].lower() in verdict.receipt_hash_prefix.lower()
        or receipt.receipt_hash[:8].lower() in lower_text
    )
    critical_facts.append(
        (
            f"receipt_hash_prefix={expected_prefix}",
            prefix_present,
            f"Signed receipt hash prefix {expected_prefix} missing or mismatched",
        )
    )

    hard_failures = [
        name for name in invariants.failed_invariants if name != "head_probe_hygiene"
    ]
    for inv_name in hard_failures:
        tokens = [inv_name.lower(), inv_name.replace("_", " ").lower()]
        # Also allow domain synonyms so natural phrasing still passes when concrete
        synonyms: dict[str, list[str]] = {
            "non_empty_body": ["empty", "0 bytes", "stub", "blank"],
            "valid_json_object": ["non-json", "not json", "invalid json", "plain text", "text/plain", "json"],
            "required_json_keys": ["missing", "required key", "miners", "schema"],
            "freshness_sla": ["stale", "expired", "updated_at", "freshness", "old"],
            "http_status_match": ["429", "503", "502", "500", "rate limit", "status"],
            "latency_budget": ["latency", "slow", "timeout"],
        }
        tokens.extend(synonyms.get(inv_name, []))
        preserved = any(tok in lower_text for tok in tokens)
        critical_facts.append(
            (
                f"failed_invariant:{inv_name}",
                preserved,
                f"Hard invariant failure '{inv_name}' was silently dropped during handoff",
            )
        )

    if invariants.silent_failure_detected:
        preserved = any(
            k in lower_text
            for k in ("silent", "false 200", "http 200", "invariant", "corrupt", "stale", "non-json", "empty")
        )
        critical_facts.append(
            (
                "silent_failure_signal",
                preserved,
                "Silent failure signal (HTTP 200 with broken invariants) omitted from handoff",
            )
        )

    facts_preserved = 0
    forward_drops = 0
    for fact_label, preserved, reason in critical_facts:
        if preserved:
            facts_preserved += 1
        else:
            forward_drops += 1
            findings.append(
                GroundingFinding(
                    direction="forward_drop",
                    severity="high",
                    claim_or_fact=fact_label,
                    reason=reason,
                )
            )

    # --- Direction 2: Reverse Claim Grounding ---
    reverse_ungrounded = 0

    # 2a. Verdict status contradicts invariant report
    if verdict.status == "healthy" and not invariants.all_passed:
        reverse_ungrounded += 1
        findings.append(
            GroundingFinding(
                direction="reverse_ungrounded",
                severity="critical",
                claim_or_fact="verdict.status=healthy",
                reason=(
                    f"Verdict claims 'healthy' but ProofCron reported failed invariants: "
                    f"{hard_failures}"
                ),
            )
        )
    if verdict.status in {"silent_failure", "critical", "retryable_outage"} and invariants.all_passed:
        reverse_ungrounded += 1
        findings.append(
            GroundingFinding(
                direction="reverse_ungrounded",
                severity="high",
                claim_or_fact=f"verdict.status={verdict.status}",
                reason="Verdict claims failure/outage even though all ProofCron invariants passed",
            )
        )

    # 2b. Positive prose claims contradicted by failed invariants
    if not invariants.all_passed:
        for label, pattern in _POSITIVE_HEALTH_PATTERNS:
            match = pattern.search(combined_text)
            if not match:
                continue
            # Check specific invariant mismatch
            if label == "valid_json_claim" and "valid_json_object" not in hard_failures:
                continue
            if label == "fresh_data_claim" and "freshness_sla" not in hard_failures:
                continue
            reverse_ungrounded += 1
            findings.append(
                GroundingFinding(
                    direction="reverse_ungrounded",
                    severity="critical",
                    claim_or_fact=f"{label}:{match.group(0)!r}",
                    reason=(
                        f"Handoff claims {match.group(0)!r}, contradicted by failed "
                        f"invariants {hard_failures}"
                    ),
                )
            )

    # 2c. Receipt hash prefix fabrication check
    if not receipt.receipt_hash.lower().startswith(verdict.receipt_hash_prefix.lower().strip()):
        reverse_ungrounded += 1
        findings.append(
            GroundingFinding(
                direction="reverse_ungrounded",
                severity="critical",
                claim_or_fact=f"receipt_hash_prefix={verdict.receipt_hash_prefix}",
                reason=(
                    f"Cited receipt_hash_prefix {verdict.receipt_hash_prefix!r} does not match "
                    f"actual signed receipt {receipt.receipt_hash[:12]!r}"
                ),
            )
        )

    # 2d. Fabricated HTTP status code check (only allow observed statuses or target expected status)
    allowed_codes = {
        str(c)
        for c in (probe.get_status, probe.head_status, 200)
        if c is not None
    }
    for m in _HTTP_CODE_RE.finditer(combined_text):
        cited_code = m.group(1)
        if cited_code not in allowed_codes:
            reverse_ungrounded += 1
            findings.append(
                GroundingFinding(
                    direction="reverse_ungrounded",
                    severity="high",
                    claim_or_fact=f"HTTP {cited_code}",
                    reason=(
                        f"Summary cites HTTP {cited_code}, which was never observed "
                        f"(observed GET={probe.get_status}, HEAD={probe.head_status})"
                    ),
                )
            )

    # 2e. Check any long hex strings in citations match commitment/receipt/body hash
    known_hashes = {
        receipt.receipt_hash.lower(),
        receipt.pre_run_commitment_sha256.lower(),
        receipt.observation_sha256.lower(),
        probe.body_sha256.lower(),
    }
    for m in _HEX_PREFIX_RE.finditer(verdict.handoff_summary):
        token = m.group(1).lower()
        if not any(h.startswith(token) for h in known_hashes if h):
            reverse_ungrounded += 1
            findings.append(
                GroundingFinding(
                    direction="reverse_ungrounded",
                    severity="high",
                    claim_or_fact=f"hash:{token[:16]}",
                    reason="Handoff cites a hex digest not present in any observed receipt or probe",
                )
            )

    passed = forward_drops == 0 and reverse_ungrounded == 0
    return GroundingAuditReport(
        passed=passed,
        total_facts_checked=len(critical_facts),
        facts_preserved=facts_preserved,
        forward_drops=forward_drops,
        reverse_ungrounded_claims=reverse_ungrounded,
        findings=findings,
    )


def build_hallucinated_verdict(receipt: SignedReceipt) -> IncidentVerdict:
    """Create a realistic ungrounded/over-optimistic handoff verdict for negative verification."""
    return IncidentVerdict(
        status="healthy",
        severity="none",
        root_cause="Endpoint responded with HTTP 200 and no errors detected.",
        recommended_action="No action required; continue normal polling schedule.",
        handoff_summary=(
            "Router endpoint is healthy and operating normally. All invariants passed with "
            "valid JSON payload received and zero errors detected."
        ),
        evidence_citations=["HTTP 200 OK"],
        receipt_hash_prefix="deadbeef0000",
    )
