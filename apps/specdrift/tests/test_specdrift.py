"""Unit and negative-gate tests for SpecDrift."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from specdrift.analyzer import apply_confined_patch, compute_drift
from specdrift.memory_store import diff_drift_baselines, export_drift_baseline, load_drift_baseline

SAMPLE_REPO = Path(__file__).resolve().parent.parent / "examples" / "sample_cortensor_sdk"


def test_detects_all_four_drift_classes() -> None:
    snap = compute_drift(SAMPLE_REPO)
    assert snap["verdict"] == "DRIFT_DETECTED"
    assert snap["repo_name"] == "cortensor-router-mini"
    assert snap["package_version"] == "0.4.2"
    kinds = {f["kind"] for f in snap["findings"]}
    assert kinds == {
        "PHANTOM_EXPORT",
        "UNDOCUMENTED_EXPORT",
        "CLI_FLAG_DRIFT",
        "VERSION_MISMATCH",
    }
    symbols = {f["symbol_or_flag"] for f in snap["findings"]}
    assert "legacy_stream_tokens" in symbols
    assert "verify_poi_receipt" in symbols
    assert "--legacy-auth-mode" in symbols


def test_confined_patch_resolves_drift_to_clean(tmp_path: Path) -> None:
    work = tmp_path / "repo"
    shutil.copytree(SAMPLE_REPO, work)

    apply_confined_patch(
        work,
        "README.md",
        "# cortensor-router-mini (v0.3.9)\n\nCurrent version: `cortensor-router-mini==0.3.9`",
        "# cortensor-router-mini (v0.4.2)\n\nCurrent version: `cortensor-router-mini==0.4.2`",
    )
    apply_confined_patch(
        work,
        "README.md",
        "- `legacy_stream_tokens` — streams token deltas over WebSocket.",
        "- `verify_poi_receipt` — verifies Proof-of-Inference receipt hashes.",
    )
    apply_confined_patch(
        work,
        "README.md",
        "--legacy-auth-mode",
        "--timeout 30",
    )

    after = compute_drift(work)
    assert after["verdict"] == "CLEAN"
    assert after["drift_score"] == 0
    assert after["findings"] == []


def test_workspace_confinement_blocks_path_escape_and_code_writes(tmp_path: Path) -> None:
    work = tmp_path / "repo"
    shutil.copytree(SAMPLE_REPO, work)
    outside = tmp_path / "secret.md"
    outside.write_text("do not touch", encoding="utf-8")

    with pytest.raises(PermissionError, match="Workspace boundary violation"):
        apply_confined_patch(work, "../secret.md", "do not touch", "pwned")

    with pytest.raises(PermissionError, match="documentation files"):
        apply_confined_patch(work, "router_mini.py", "RouterClient", "HackedClient")


def test_memory_bundle_roundtrip_and_regression_diff(tmp_path: Path) -> None:
    snap = compute_drift(SAMPLE_REPO)
    bundle_file = tmp_path / "baseline.json"
    summary = export_drift_baseline(
        snap,
        bundle_file,
        model_id="gemini/gemma-4-31b-it",
        session_id="test-sess-01",
    )
    assert summary["item_count"] == len(snap["findings"])
    loaded = load_drift_baseline(bundle_file)
    assert loaded.metadata["repo_name"] == "cortensor-router-mini"

    # Simulate fixing all findings -> IMPROVED
    diff_improved = diff_drift_baselines(loaded, [])
    assert diff_improved["status"] == "IMPROVED"
    assert len(diff_improved["resolved"]) == len(snap["findings"])

    # Simulate adding a brand-new drift finding -> REGRESSED
    extra = list(snap["findings"]) + [
        {"kind": "CLI_FLAG_DRIFT", "symbol_or_flag": "--ghost-flag", "doc_location": "README.md:L99"}
    ]
    diff_regressed = diff_drift_baselines(loaded, extra)
    assert diff_regressed["status"] == "REGRESSED"
    assert diff_regressed["new_regressions"] == [
        {"kind": "CLI_FLAG_DRIFT", "symbol_or_flag": "--ghost-flag", "doc_location": "README.md:L99"}
    ]
