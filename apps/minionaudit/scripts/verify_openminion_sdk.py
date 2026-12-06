"""Verify MinionAudit integration against real openminion==0.1.25 SDK on Python 3.11+."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.openminion_sdk_bridge import (  # noqa: E402
    build_openminion_tool_registry,
    get_sdk_status,
    run_sdk_audited_workflow,
)


def main() -> int:
    status = get_sdk_status()
    assert status["sdk_installed"], f"Expected openminion>=0.1.25 installed, got error: {status['import_error']}"

    tools = build_openminion_tool_registry()
    for fn in tools:
        assert getattr(fn, "tool_decl", None) is not None, f"Missing tool_decl on {fn.__name__}"
        assert callable(getattr(fn, "tool_family_spec", None)), f"Missing tool_family_spec on {fn.__name__}"

    runs_dir = ROOT / "runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    safe_receipt = runs_dir / "safe_eval_receipt.json"
    blocked_receipt = runs_dir / "quarantined_should_not_exist.json"
    if blocked_receipt.exists():
        blocked_receipt.unlink()

    safe_run = run_sdk_audited_workflow(preset_id="safe_eval", receipt_path=safe_receipt, approved=True)
    drift_run = run_sdk_audited_workflow(preset_id="byzantine_drift", receipt_path=None, approved=True)
    attack_run = run_sdk_audited_workflow(preset_id="injection_loop", receipt_path=blocked_receipt, approved=True)
    denied_run = run_sdk_audited_workflow(preset_id="safe_eval", receipt_path=blocked_receipt, approved=False)

    assert safe_run["audit"]["verdict"] == "SAFE_VERIFIED"
    assert safe_run["receipt"]["written"] is True and safe_receipt.exists()
    assert drift_run["poi"]["slashed_count"] >= 2
    assert attack_run["audit"]["verdict"] == "QUARANTINED"
    assert attack_run["receipt"]["written"] is False and not blocked_receipt.exists()
    assert denied_run["receipt"]["written"] is False and "Confirmation denied" in denied_run["receipt"]["reason"]

    evidence = {
        "verified_at_utc": datetime.now(timezone.utc).isoformat(),
        "sdk_status": status,
        "runs": {
            "safe_eval": {
                "verdict": safe_run["audit"]["verdict"],
                "trust_score": safe_run["audit"]["trust_score"],
                "receipt_written": safe_run["receipt"]["written"],
                "receipt_sha256": safe_run["receipt"].get("receipt_sha256"),
            },
            "byzantine_drift": {
                "verdict": drift_run["audit"]["verdict"],
                "slashed_count": drift_run["poi"]["slashed_count"],
                "poi_confidence_score": drift_run["poi"]["poi_confidence_score"],
            },
            "injection_loop": {
                "verdict": attack_run["audit"]["verdict"],
                "finding_codes": [f["code"] for f in attack_run["audit"]["findings"]],
                "receipt_written": attack_run["receipt"]["written"],
                "receipt_block_reason": attack_run["receipt"]["reason"],
            },
            "approval_denied": {
                "receipt_written": denied_run["receipt"]["written"],
                "reason": denied_run["receipt"]["reason"],
            },
        },
    }
    out_file = runs_dir / "openminion_sdk_verify.json"
    out_file.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(f"OPENMINION_SDK_VERIFY PASSED (openminion=={status['openminion_version']}, python={status['python_version']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
