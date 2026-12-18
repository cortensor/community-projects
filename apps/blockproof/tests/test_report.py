from blockproof.core import evidence_digest
from blockproof.report import render_report


def payload():
    p = {
        "suite": "blockproof-0.1",
        "score": {"passed": 1, "total": 2, "percent": 50, "by_block": {"tools": {"passed": 1, "total": 2}}},
        "results": [
            {"task_id": "a", "block": "tools", "passed": True, "detail": "ok", "run_id": "r1", "elapsed_ms": 12},
            {"task_id": "b", "block": "tools", "passed": False, "detail": "<script>alert(1)</script>", "run_id": None, "elapsed_ms": 9},
        ],
    }
    p["evidence_sha256"] = evidence_digest(p)
    return p


def test_report_escapes_evidence():
    html = render_report(payload(), "test provider")
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_report_shows_score_and_digest():
    p = payload()
    html = render_report(p, "test provider")
    assert "1/2" in html
    assert p["evidence_sha256"] in html
    assert "prefers-color-scheme:dark" in html


def test_report_shows_sdk_probes():
    p = payload()
    p["sdk_probes"] = [{"probe_id": "config-roundtrip", "block": "config",
                        "passed": True, "detail": "roundtrip ok", "elapsed_ms": 3}]
    p["probe_score"] = {"passed": 1, "total": 1}
    p["evidence_sha256"] = evidence_digest(p)
    html = render_report(p, "test provider")
    assert "Deterministic SDK probes 1/1" in html
    assert "config-roundtrip" in html
