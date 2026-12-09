import json

from smokejack.checks import CheckFile
from smokejack.diagnose import DiagnosisOutcome
from smokejack.models import Diagnosis
from smokejack.redact import Redactor
from smokejack.report import build_report, render_markdown, write_report
from test_diagnose import fake_result


def test_report_contains_diagnosis_drafts_and_no_secrets(tmp_path):
    r = fake_result()
    r.stdout = "key sk-or-v1-abcdefghijklmnop1234567890"
    outcome = DiagnosisOutcome(
        step_id="tool_agent", diagnosis=Diagnosis(
            summary="Tool hidden.", suspected_root_cause="profile_inactive", file_refs=["a.py:1"],
            is_known_upstream=True, upstream_refs=["https://github.com/o/r/issues/248"], confidence="high",
            suggested_fix="register a profile"),
        draft_file="tool-agent.md", tool_calls=[{"tool": "step_evidence", "status": "succeeded"}],
        llm_calls=3, total_tokens=1234, duration_s=40.0)
    report = build_report(
        CheckFile(name="OpenMinion", repo="o/r", steps=[]), [r], env={"openminion": "0.1.4"},
        outcomes={"tool_agent": outcome},
        diag_info={"workaround": {"path": "exposure_profile", "hidden_before": {"x": "profile_inactive"}},
                   "approvals": [{"tool": "save_issue_draft", "decision": "approved (--yes)"}]},
        upstream_history=[{"query": "tool hidden", "cached": False, "note": "", "results": [
            {"kind": "pr", "number": 250, "state": "merged", "title": "Expose @tool", "url": "https://x/250"}]}],
        no_model=False, redact=Redactor())
    md_path, json_path = write_report(tmp_path / "out", report)
    md, js = md_path.read_text(), json_path.read_text()
    assert "sk-or-v1" not in md and "sk-or-v1" not in js
    assert "| `tool_agent` | FAIL | 0 |" in md
    assert "Tool exposure path: `exposure_profile`" in md
    assert "Known upstream: yes" in md and "issues/248" in md
    assert "pr #250 [merged] Expose @tool" in md
    assert "Issue draft: `issues/tool-agent.md`" in md
    data = json.loads(js)
    assert data["steps"][0]["diagnosis"]["confidence"] == "high"
    assert data["steps"][0]["diagnosis_meta"]["total_tokens"] == 1234
    assert data["summary"] == {"pass": 0, "fail": 1, "error": 0}


def test_passing_step_has_no_evidence_block():
    r = fake_result()
    r.status = "pass"
    r.assertions = [(k, type(a)(True, a.description, "ok", a.why)) for k, a in r.assertions]
    report = build_report(CheckFile(name="X", repo="", steps=[]), [r], env={}, outcomes={}, diag_info=None,
                          upstream_history=[], no_model=True, redact=Redactor())
    md = render_markdown(report)
    assert "<details>" not in md and "1 passed, 0 failed" in md
