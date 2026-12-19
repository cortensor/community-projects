import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_committed_benchmark_is_labelled_and_not_a_model_run():
    payload = json.loads((ROOT / "runs" / "benchmark" / "results.json").read_text(encoding="utf-8"))
    summary = payload["summary"]
    assert summary["cases"] == 17
    assert summary["verdict_correct"] == 17
    assert summary["rollback_correct"] == 17
    assert summary["match_detected"] == summary["match_cases"] == 6
    assert summary["mismatch_detected"] == summary["mismatch_cases"] == 9
    assert summary["denial_ok"] == summary["denial_checks"] == 16
    assert summary["mode"] == "replay"
    assert summary["provider_comparison"] == "not run"
    assert summary["model"] is None
    assert len(payload["cases"]) == 17
