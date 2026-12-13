"""OpenMinion @tool suite for PoI consensus probing, hygiene scans, and gated report writes."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any

from openminion import tool

from cortensor_poi_sentinel.models import ConfigHygieneFinding, ConsensusMetrics, MinerSample
from cortensor_poi_sentinel.scanner import (
    compute_consensus,
    probe_endpoint,
    redact_secrets,
    scan_workspace_hygiene,
)


@dataclass
class EvidenceLedger:
    """In-run deterministic record of observed tool results for critic grounding."""

    hygiene_findings: list[ConfigHygieneFinding] = field(default_factory=list)
    samples: list[MinerSample] = field(default_factory=list)
    consensus: ConsensusMetrics | None = None
    reports_written: list[str] = field(default_factory=list)

    def snapshot(self) -> dict[str, Any]:
        return {
            "hygiene_issue_count": len(self.hygiene_findings),
            "hygiene_rule_ids": [item.rule_id for item in self.hygiene_findings],
            "sample_count": len(self.samples),
            "consensus": self.consensus.model_dump() if self.consensus else None,
            "reports_written": list(self.reports_written),
        }


def build_sentinel_tools(
    *,
    workspace_dir: Path,
    report_dir: Path,
    ledger: EvidenceLedger,
    api_key: str = "",
) -> dict[str, Any]:
    """Build scoped OpenMinion @tool callables bound to workspace, report dir, and ledger."""
    resolved_workspace = workspace_dir.resolve()
    resolved_report_dir = report_dir.resolve()

    @tool(min_scope="READ_ONLY", idempotent=True)
    def inspect_workspace_config(target_subdir: str = "") -> str:
        """Scan a Cortensor/OpenMinion project directory for config and secret hygiene risks."""
        candidate = (resolved_workspace / target_subdir).resolve() if target_subdir else resolved_workspace
        if not candidate.is_relative_to(resolved_workspace):
            return json.dumps({"ok": False, "error": "target_subdir escapes workspace root"})
        findings = scan_workspace_hygiene(candidate)
        ledger.hygiene_findings = findings
        return json.dumps(
            {
                "ok": True,
                "workspace": str(candidate),
                "hygiene_issue_count": len(findings),
                "findings": [item.model_dump() for item in findings],
            },
            ensure_ascii=True,
        )

    @tool(min_scope="READ_ONLY", idempotent=True)
    def probe_poi_consensus(
        prompt: str,
        endpoints_json: str,
        model: str = "gpt-oss-20b",
        expected_keys_json: str = "[]",
    ) -> str:
        """Probe multiple Cortensor/OpenAI-compatible endpoints and compute PoI consensus metrics."""
        try:
            endpoints = json.loads(endpoints_json)
            expected_keys = json.loads(expected_keys_json)
        except json.JSONDecodeError as exc:
            return json.dumps({"ok": False, "error": f"Invalid JSON argument: {exc.msg}"})

        if not isinstance(endpoints, list) or not endpoints:
            return json.dumps({"ok": False, "error": "endpoints_json must be a non-empty JSON array"})

        samples: list[MinerSample] = []
        for idx, item in enumerate(endpoints, start=1):
            if isinstance(item, str):
                endpoint_url = item
                session_id = idx
                item_model = model
            elif isinstance(item, dict):
                endpoint_url = str(item.get("endpoint", "")).strip()
                session_id = int(item.get("session_id", idx))
                item_model = str(item.get("model", model)).strip() or model
            else:
                continue
            if not endpoint_url:
                continue
            samples.append(
                probe_endpoint(
                    endpoint=endpoint_url,
                    prompt=prompt,
                    model=item_model,
                    session_id=session_id,
                    api_key=api_key,
                    expected_keys=[str(k) for k in expected_keys]
                    if isinstance(expected_keys, list)
                    else [],
                )
            )

        consensus = compute_consensus(samples)
        ledger.samples = samples
        ledger.consensus = consensus
        return json.dumps(
            {
                "ok": True,
                "consensus": consensus.model_dump(),
                "samples": [s.model_dump() for s in samples],
            },
            ensure_ascii=True,
        )

    @tool(min_scope="READ_ONLY", idempotent=True)
    def verify_evidence_claims(claimed_metrics_json: str) -> str:
        """Cross-check claimed consensus ratio and hygiene count against recorded evidence."""
        try:
            claimed = json.loads(claimed_metrics_json)
        except json.JSONDecodeError as exc:
            return json.dumps({"ok": False, "error": f"Invalid claimed_metrics_json: {exc.msg}"})

        mismatches: list[str] = []
        if not isinstance(claimed, dict):
            return json.dumps({"ok": False, "error": "claimed_metrics_json must be a JSON object"})

        claimed_hygiene = claimed.get("hygiene_issue_count")
        actual_hygiene = len(ledger.hygiene_findings)
        if claimed_hygiene is not None and int(claimed_hygiene) != actual_hygiene:
            mismatches.append(
                f"hygiene_issue_count mismatch: claimed={claimed_hygiene}, observed={actual_hygiene}"
            )

        claimed_agreement = claimed.get("agreement_ratio")
        if ledger.consensus is not None and claimed_agreement is not None:
            if abs(float(claimed_agreement) - ledger.consensus.agreement_ratio) > 0.01:
                mismatches.append(
                    f"agreement_ratio mismatch: claimed={claimed_agreement}, "
                    f"observed={ledger.consensus.agreement_ratio}"
                )

        return json.dumps(
            {
                "ok": True,
                "grounded": len(mismatches) == 0,
                "mismatches": mismatches,
                "observed_ledger": ledger.snapshot(),
            },
            ensure_ascii=True,
        )

    @tool(min_scope="WRITE_SAFE", idempotent=False)
    def write_audit_report(filename: str, content: str) -> str:
        """Write a redacted PoI audit report file inside the approved report directory."""
        clean_name = Path(filename).name
        if not clean_name or clean_name in {".", ".."} or clean_name != filename.strip():
            return json.dumps(
                {"ok": False, "error": "filename must be a plain basename inside report_dir"}
            )
        resolved_report_dir.mkdir(parents=True, exist_ok=True)
        target = (resolved_report_dir / clean_name).resolve()
        if not target.is_relative_to(resolved_report_dir):
            return json.dumps({"ok": False, "error": "target escapes report_dir"})
        safe_content = redact_secrets(content)
        target.write_text(safe_content, encoding="utf-8")
        ledger.reports_written.append(str(target))
        return json.dumps({"ok": True, "path": str(target), "bytes": len(safe_content.encode("utf-8"))})

    return {
        "inspect_workspace_config": inspect_workspace_config,
        "probe_poi_consensus": probe_poi_consensus,
        "verify_evidence_claims": verify_evidence_claims,
        "write_audit_report": write_audit_report,
    }
