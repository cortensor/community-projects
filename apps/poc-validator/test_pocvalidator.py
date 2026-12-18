"""Plumbing tests for PoC Validator — no model calls.

Verifies: verdict parsing/validation, the demo target's real behaviour
(XSS reflects, SQLi does not leak), and the approval-gated run_poc tool
writing its result file.
"""
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import pytest

from pocvalidator import fallback_verdict, make_tools, parse_verdict

DEMO = Path(__file__).parent / "demo"
PORT = 18098
TARGET = f"http://127.0.0.1:{PORT}"


@pytest.fixture(scope="module")
def server():
    proc = subprocess.Popen(
        [sys.executable, str(DEMO / "vuln_app.py"), str(PORT)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        for _ in range(50):
            try:
                urllib.request.urlopen(TARGET + "/search?q=ping", timeout=1)
                break
            except Exception:
                time.sleep(0.1)
        yield proc
    finally:
        proc.terminate()
        proc.wait(timeout=5)


def test_parse_verdict_valid():
    v = parse_verdict(
        'result: {"claim": "xss", "expected_effect": "REFLECTED", '
        '"severity": "high", "verdict": "confirmed"}'
    )
    assert v.claim == "xss"
    assert v.severity == "high"


def test_parse_verdict_bad_severity():
    with pytest.raises(ValueError):
        parse_verdict('{"claim": "x", "expected_effect": "y", "severity": "huge", "verdict": "confirmed"}')


def test_xss_reflects(server):
    with urllib.request.urlopen(TARGET + "/search?q=%3Cscript%3Ealert(1)%3C/script%3E", timeout=5) as resp:
        body = resp.read().decode()
    assert "<script>alert(1)</script>" in body


def test_sqli_does_not_leak(server):
    with pytest.raises(Exception):
        urllib.request.urlopen(TARGET + "/user?id=%27%20OR%201%3D1%20--", timeout=5)


def test_run_poc_tool(server, tmp_path):
    read_file, run_poc = make_tools(tmp_path, TARGET)
    assert "reflected XSS" in read_file(str(DEMO / "report_xss.md"))
    out = run_poc(str(DEMO / "poc_xss.py"))
    assert "REFLECTED" in out
    result = json.loads((tmp_path / "poc-result.json").read_text())
    assert "REFLECTED" in result["output"]
    out2 = run_poc(str(DEMO / "poc_sqli.py"))
    assert "NOT LEAKED" in out2


def test_fallback_verdict_uses_declared_marker():
    report = (DEMO / "report_xss.md").read_text()
    v = fallback_verdict(report, "REFLECTED\n")
    assert v.expected_effect == "REFLECTED"
    assert v.verdict == "confirmed"
    v2 = fallback_verdict(report, "NOT REFLECTED\n")
    assert v2.verdict == "not confirmed"


def test_fallback_verdict_refuses_without_observation():
    report = (DEMO / "report_sqli.md").read_text()
    with pytest.raises(ValueError):
        fallback_verdict(report, "")
