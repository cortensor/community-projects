"""Offline tests: no API key or network needed. Run with:  python -m pytest -q"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import phishtools  # noqa: E402

SAMPLES = ROOT / "samples"


@pytest.fixture(autouse=True)
def _configure():
    phishtools.configure(SAMPLES)


@pytest.mark.parametrize("name,verdict", [
    ("01-bank-alert.eml", "phishing"),
    ("02-invoice-attachments.eml", "phishing"),
    ("03-node-rewards.eml", "phishing"),
    ("04-it-maintenance.eml", "likely_safe"),
])
def test_baseline_verdicts(name, verdict):
    assert phishtools.evaluate(name)["baseline_verdict"] == verdict


def test_key_indicators():
    ids = lambda n: {t["rule_id"] for t in phishtools.evaluate(n)["triggered"]}
    assert {"LINK-TEXT-MISMATCH", "LINK-IP-HOST", "DOM-LOOKALIKE", "HDR-DISPLAY-SPOOF"} <= ids("01-bank-alert.eml")
    assert {"ATT-EXECUTABLE", "ATT-DOUBLE-EXT", "ATT-MACRO", "ATT-MARKUP"} <= ids("02-invoice-attachments.eml")
    assert {"BODY-AI-INJECTION", "BODY-HIDDEN-TEXT", "DOM-LOOKALIKE"} <= ids("03-node-rewards.eml")


def test_lookalikes():
    assert phishtools.lookalike_of("northwindbank.example") is None
    assert phishtools.lookalike_of("www.northwindbank.example") is None
    assert phishtools.lookalike_of("northw1ndbank.example")
    assert phishtools.lookalike_of("xn--ndenet-wqf.example")  # Cyrillic o
    assert phishtools.lookalike_of("unrelated.example") is None


@pytest.mark.parametrize("bad", ["../README.md", "../../etc/passwd", "..\\phishcheck.py", "notes.txt", "missing.eml"])
def test_sandbox_refuses(bad):
    with pytest.raises(phishtools.SandboxError):
        phishtools.parse_email(bad)
    assert "error" in phishtools.scan_email(bad)  # tools return an error instead of raising


def test_tools_are_read_only():
    for fn in phishtools.ALL_TOOLS:
        decl = fn.tool_decl
        assert decl.min_scope == "READ_ONLY" and not decl.dangerous


def test_offline_cli(tmp_path):
    out = tmp_path / "reports"
    proc = subprocess.run([sys.executable, str(ROOT / "phishcheck.py"), str(SAMPLES), "--offline", "--out", str(out)],
                          capture_output=True, text=True, cwd=tmp_path)
    assert proc.returncode == 1, proc.stderr  # 1 = phishing found
    summary = (out / "TRIAGE_SUMMARY.md").read_text(encoding="utf-8")
    assert "3 phishing" in summary
    assert len(list(out.glob("*.report.md"))) == 4


def test_echo_provider_end_to_end(tmp_path):
    """Exercises Agent + run_stream + forced_tools + output_type + subagent wiring with OpenMinion's echo provider.
    Echo repeats the prompt, so we plant a valid JSON reply in the prompt: the SDK rejects the echoed text,
    PhishCheck recovers the JSON, the lenient verdict triggers the reviewer subagent."""
    env = {**os.environ, "OPENMINION_HOME": str(tmp_path), "OPENMINION_DATA_ROOT": str(tmp_path / ".openminion")}
    subprocess.run(["openminion", "config", "init", "--provider", "echo", "--force"], env=env, cwd=tmp_path,
                   check=True, capture_output=True)
    code = (
        "import sys, json; sys.path.insert(0, %r); import phishcheck\n"
        "phishcheck.SCHEMA_HINT = json.dumps({'verdict':'likely_safe','confidence':'low','summary':'test',"
        "'indicators':[],'recommended_actions':['test'],'user_warning':'test'})\n"
        "sys.exit(phishcheck.main([%r, '--out', 'reports', '--pipeline', 'single', '--schema-in', 'prompt']))\n" % (str(ROOT), str(SAMPLES / "01-bank-alert.eml"))
    )
    proc = subprocess.run([sys.executable, "-c", code], env=env, cwd=tmp_path, capture_output=True, text=True, timeout=300)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "asking reviewer subagent" in proc.stdout
    data = json.loads((tmp_path / "reports" / "01-bank-alert.report.json").read_text(encoding="utf-8"))
    # Model (echo) said likely_safe; the reviewer could not be parsed, so the stricter rules verdict wins.
    assert data["final_verdict"] == "phishing"


def test_echo_two_stage_pipeline(tmp_path):
    """Analyst agent (tools, no output_type) then formatter subagent (output_type=PhishReport), with echo."""
    env = {**os.environ, "OPENMINION_HOME": str(tmp_path), "OPENMINION_DATA_ROOT": str(tmp_path / ".openminion")}
    subprocess.run(["openminion", "config", "init", "--provider", "echo", "--force"], env=env, cwd=tmp_path,
                   check=True, capture_output=True)
    code = (
        "import sys, json; sys.path.insert(0, %r); import phishcheck\n"
        "phishcheck.SCHEMA_HINT = json.dumps({'verdict':'phishing','confidence':'high','summary':'echo',"
        "'indicators':[],'recommended_actions':['echo'],'user_warning':'echo'})\n"
        "sys.exit(phishcheck.main([%r, '--out', 'reports']))\n" % (str(ROOT), str(SAMPLES / "02-invoice-attachments.eml"))
    )
    proc = subprocess.run([sys.executable, "-c", code], env=env, cwd=tmp_path, capture_output=True, text=True, timeout=300)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert "[formatter]" in proc.stdout
    data = json.loads((tmp_path / "reports" / "02-invoice-attachments.report.json").read_text(encoding="utf-8"))
    assert data["report"]["summary"] == "echo"  # formatter output recovered and used
    assert data["meta"]["pipeline"] == "two-stage"


def test_parse_real_analyst_output():
    """Real analyst text from run 5 (Groq openai/gpt-oss-120b, 18 Dec 2026) parses into a valid PhishReport."""
    import phishcheck
    text = (ROOT / "tests" / "fixtures" / "groq-gpt-oss-120b-run5-analysis.txt").read_text(encoding="utf-8")
    rep = phishcheck.parse_analysis(text, phishtools.evaluate("01-bank-alert.eml"))
    assert rep is not None and rep.verdict == "phishing" and rep.confidence == "high"
    assert len(rep.recommended_actions) == 4 and rep.user_warning.startswith("Do NOT click")
    assert phishcheck.parse_analysis("no headings here", phishtools.evaluate("01-bank-alert.eml")) is None
