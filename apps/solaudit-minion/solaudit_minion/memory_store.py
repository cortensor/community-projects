"""Portable cross-run audit baseline storage built on OpenMinion MemoryBundle."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openminion import MemoryBundle
from openminion.modules.memory.portability import (
    export_bundle,
    import_bundle,
    load_bundle,
    save_bundle,
)

from .models import AuditVerdict, ContractSnapshot, RemediationDelta


def compute_remediation_delta(
    bundle_path: Path,
    snapshot: ContractSnapshot,
    verdict: AuditVerdict,
) -> RemediationDelta:
    """Compare current audit findings against the last stored MemoryBundle baseline."""
    current_rules = sorted(
        {
            (f.rule_id or f.finding_id)
            for f in verdict.findings
            if (f.rule_id or f.finding_id)
        }
        | {s.rule_id for s in snapshot.signals}
    )

    if not bundle_path.exists():
        return RemediationDelta(
            previous_run_sha256=None,
            fixed_rules=[],
            persisting_rules=[],
            new_rules=current_rules,
            summary=(
                f"Initial baseline recorded ({len(current_rules)} active rule(s): "
                f"{', '.join(current_rules) or 'none'})."
            ),
        )

    prior_bundle = load_bundle(bundle_path)
    _receipt = import_bundle(prior_bundle, trust_mode="direct")
    prior_items = [item for item in prior_bundle.items if isinstance(item, dict)]
    if not prior_items:
        return RemediationDelta(
            previous_run_sha256=None,
            new_rules=current_rules,
            summary="Prior MemoryBundle was empty; initialized baseline.",
        )

    latest = prior_items[-1]
    prev_sha = str(latest.get("contract_sha256") or "") or None
    prev_rules = set(str(r) for r in (latest.get("active_rules") or []))
    curr_set = set(current_rules)

    fixed = sorted(prev_rules - curr_set)
    persisting = sorted(prev_rules & curr_set)
    new = sorted(curr_set - prev_rules)

    if prev_sha == snapshot.sha256:
        summary = (
            f"Re-audit of identical contract revision (sha256:{snapshot.sha256[:12]}): "
            f"{len(persisting)} persisting rule(s)."
        )
    else:
        summary = (
            f"Since sha256:{(prev_sha or 'unknown')[:12]}: "
            f"{len(fixed)} FIXED ({', '.join(fixed) or 'none'}), "
            f"{len(persisting)} PERSISTING ({', '.join(persisting) or 'none'}), "
            f"{len(new)} NEW ({', '.join(new) or 'none'})."
        )

    return RemediationDelta(
        previous_run_sha256=prev_sha,
        fixed_rules=fixed,
        persisting_rules=persisting,
        new_rules=new,
        summary=summary,
    )


def persist_audit_memory_bundle(
    bundle_path: Path,
    snapshot: ContractSnapshot,
    verdict: AuditVerdict,
    *,
    session_id: str,
) -> dict[str, Any]:
    """Append the current audit summary to an OpenMinion MemoryBundle JSON file."""
    bundle_path.parent.mkdir(parents=True, exist_ok=True)
    prior_items: list[dict[str, Any]] = []
    if bundle_path.exists():
        existing = load_bundle(bundle_path)
        prior_items = [item for item in existing.items if isinstance(item, dict)]

    active_rules = sorted(
        {
            (f.rule_id or f.finding_id)
            for f in verdict.findings
            if (f.rule_id or f.finding_id)
        }
        | {s.rule_id for s in snapshot.signals}
    )

    entry = {
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "session_id": session_id,
        "contract_name": verdict.contract_name,
        "contract_sha256": snapshot.sha256,
        "risk_rating": verdict.risk_rating,
        "finding_count": len(verdict.findings),
        "active_rules": active_rules,
        "executive_summary": verdict.executive_summary,
    }
    prior_items.append(entry)
    bundle: MemoryBundle = export_bundle(
        prior_items,
        metadata={
            "app": "solaudit-minion",
            "contract_name": verdict.contract_name,
            "session_id": session_id,
            "total_revisions": len(prior_items),
        },
    )
    save_bundle(bundle, bundle_path)
    return import_bundle(bundle, trust_mode="direct")
