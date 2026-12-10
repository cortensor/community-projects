"""Portable drift baseline storage built on openminion.MemoryBundle."""

from __future__ import annotations

import datetime
from pathlib import Path
from typing import Any

from openminion import MemoryBundle
from openminion.modules.memory.portability import export_bundle, import_bundle, load_bundle, save_bundle


def export_drift_baseline(
    report: dict[str, Any],
    bundle_path: Path,
    *,
    model_id: str,
    session_id: str,
) -> dict[str, Any]:
    """Export drift findings into a portable OpenMinion MemoryBundle file."""
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    items: list[dict[str, Any]] = []
    for idx, f in enumerate(report.get("findings") or [], 1):
        items.append(
            {
                "id": f"drift-{idx:03d}-{f['kind'].lower()}",
                "kind": "contract_drift_finding",
                "drift_kind": f["kind"],
                "severity": f["severity"],
                "symbol_or_flag": f["symbol_or_flag"],
                "doc_location": f["doc_location"],
                "source_location": f["source_location"],
                "evidence": f["evidence"],
                "observed_at": now_iso,
            }
        )
    bundle = export_bundle(
        items,
        metadata={
            "tool": "specdrift",
            "repo_name": report.get("repo_name", "unknown"),
            "package_version": report.get("package_version", "0.0.0"),
            "drift_score": report.get("drift_score", 0),
            "verdict": report.get("verdict", "CLEAN"),
            "model_id": model_id,
            "session_id": session_id,
            "recorded_at": now_iso,
        },
    )
    bundle_path.parent.mkdir(parents=True, exist_ok=True)
    save_bundle(bundle, bundle_path)
    summary = import_bundle(bundle, trust_mode="candidate")
    return {
        "bundle_path": str(bundle_path),
        "bundle_version": summary["bundle_version"],
        "item_count": summary["item_count"],
        "trust_mode": summary["trust_mode"],
    }


def load_drift_baseline(bundle_path: Path) -> MemoryBundle:
    """Load and validate a MemoryBundle safely (guarding against upstream issue on malformed payloads)."""
    bundle = load_bundle(bundle_path)
    if not isinstance(bundle.items, list) or not all(isinstance(it, dict) for it in bundle.items):
        raise ValueError("Corrupt MemoryBundle: items must be a list of dict records")
    if not isinstance(bundle.metadata, dict):
        raise ValueError("Corrupt MemoryBundle: metadata must be a JSON object")
    return bundle


def diff_drift_baselines(previous: MemoryBundle, current_findings: list[dict[str, Any]]) -> dict[str, Any]:
    """Compare current drift findings against a prior OpenMinion MemoryBundle baseline."""
    prev_keys = {
        (str(it.get("drift_kind", "")), str(it.get("symbol_or_flag", "")), str(it.get("doc_location", "")))
        for it in previous.items
    }
    curr_keys = {
        (str(f.get("kind", "")), str(f.get("symbol_or_flag", "")), str(f.get("doc_location", "")))
        for f in current_findings
    }
    new_regressions = sorted(curr_keys - prev_keys)
    resolved = sorted(prev_keys - curr_keys)
    unchanged = sorted(curr_keys & prev_keys)
    return {
        "previous_count": len(prev_keys),
        "current_count": len(curr_keys),
        "new_regressions": [{"kind": k, "symbol_or_flag": s, "doc_location": d} for k, s, d in new_regressions],
        "resolved": [{"kind": k, "symbol_or_flag": s, "doc_location": d} for k, s, d in resolved],
        "unchanged_count": len(unchanged),
        "status": "REGRESSED" if new_regressions else ("IMPROVED" if resolved else "STABLE"),
    }
